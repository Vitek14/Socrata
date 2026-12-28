"""Offline regression tests for course creation, session coverage, progress and Anki."""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlmodel import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
work = tempfile.TemporaryDirectory()
root = Path(work.name)
os.environ.update(DATABASE_URL=f"sqlite:///{(root / 'test.db').as_posix()}",
                  STORAGE_DIR=str(root / 'storage'), SOCRATA_DATA_DIR=str(root),
                  SOCRATA_LIBRARY_DIR=str(root / 'runtime'), LLM_MODEL="test", MINERU_PYTHON="")

# The application initialises its storage and engine on import, so the
# isolated paths above must be in place first.
from app.core.db import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Chapter, Project, ReadingSession, SocraticMessage  # noqa: E402
from app.services import llm_client, mineru, planner, settings, socratic  # noqa: E402


COURSE = {"title": "Geometry", "lessons": [
    {"title": name, "objectives": ["Explain sides", "Calculate perimeter"],
     "reading": f"{name} are plane figures. Add up the sides to find the perimeter. For example, 3 + 4 + 5 = 12."}
    for name in ("Triangles", "Squares", "Pentagons")]}


class Study(unittest.TestCase):
    def setUp(self):
        if Path(engine.url.database).resolve() != (root / 'test.db').resolve():
            self.skipTest('Must run with an isolated test database')
        self.client = TestClient(app).__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.addCleanup(self.clear)

    def clear(self):
        for p in self.client.get('/api/projects').json():
            self.assertEqual(self.client.delete(f"/api/projects/{p['id']}").status_code, 204)

    def topic(self):
        with patch.object(llm_client, 'chat_completion_text', return_value=json.dumps(COURSE)) as generate:
            r = self.client.post('/api/projects/topic', json={'topic': 'Geometry'})
            self.assertEqual(r.status_code, 201, r.text)
            generate.assert_called_once()
        p = self.client.get(f"/api/projects/{r.json()['id']}").json()
        self.assertEqual(p['source_kind'], 'topic')
        self.assertEqual(len(p['plan']['sessions']), 3)
        self.assertEqual(len(p['chapters']), 3)
        return p

    def test_topic_and_progress(self):
        p = self.topic()
        sid = self.client.post(f"/api/sessions/project/{p['id']}", json={}).json()['id']
        path = f'/api/sessions/{sid}'
        with patch.object(llm_client, 'stream_chat_completion', side_effect=[
            iter(['[[STATUS:ask]]\n[[COVERED:0,1]]\n[[GAPS:["invented"]]]\n[[TASK:{"title":"Solve","prompt":"Sum the three sides"}]]\n']),
            iter(['[[CHECK:{"verdict":"pass","feedback":"Correct"}]]\n[[COVERED:0]]\nWhat about a square?']),
            iter(['[[COVERED:1]]\n[[STATUS:close]]\nGood job.'])
        ]):
            start = self.client.post(path + '/socratic/start', json={})
            self.assertIn('"task": {', start.text)
            self.assertEqual(self.client.get(path).json()['covered_objectives'], [])
            self.assertEqual(self.client.get('/api/progress').json()['totals']['gaps_open'], 0)
            self.assertEqual(self.client.post(path + '/socratic/start', json={}).status_code, 409)
            self.assertEqual(self.client.post(path + '/socratic/reply', json={'content':'  '}).status_code, 422)
            for answer in ('12', '4x'):
                reply = self.client.post(path + '/socratic/reply', json={'content': answer})
                self.assertIn('event: turn', reply.text)
        self.assertIn('event: done', reply.text)
        messages = self.client.get(path + '/messages').json()
        self.assertEqual([m['kind'] for m in messages], ['task', 'answer', 'check', 'question', 'answer', 'closing'])
        self.assertEqual(len(self.client.get(path).json()['covered_objectives']), 2)
        with Session(engine) as db:
            # Neither a repeated coverage marker nor an orphan check counts twice.
            for kind, content in [('covered', '[1,99]'), ('check', '{"verdict":"pass"}'), ('retrieved', 'NOT CHAT' * 1000)]:
                db.add(SocraticMessage(session_id=sid, role='assistant', kind=kind, content=content))
            for day in range(1, 17):
                db.add(SocraticMessage(session_id=sid, role='user', kind='answer', content='x' * 1000,
                                       created_at=dt.datetime.now(dt.UTC) - dt.timedelta(days=day)))
            db.commit()
            reading = db.get(ReadingSession, sid)
            state = socratic.build_state(db, reading, db.get(Chapter, reading.chapter_id), ['A', 'B'])
            self.assertEqual(state.covered, [0, 1])
            self.assertLessEqual(sum(len(m['content']) for m in state.history), 3200)
        summary = self.client.get('/api/progress').json()
        t = summary['totals']
        self.assertEqual((t['objectives_covered'], t['objectives_total']), (2, 6))
        self.assertEqual((t['exercises_passed'], t['exercises']), (1, 1))
        self.assertEqual((t['chapters_done'], t['sessions_completed']), (1, 1))
        self.assertEqual(t['streak_days'], 17)
        self.assertEqual(summary['activity'][-1]['count'], 2)

    def test_invalid_topic_is_atomic(self):
        self.assertEqual(self.client.post('/api/projects/topic', json={'topic': '   '}).status_code, 422)
        with patch.object(llm_client, 'chat_completion_text', return_value='{"lessons":[]}'):
            self.assertEqual(self.client.post('/api/projects/topic', json={'topic': 'Golf'}).status_code, 502)
        self.assertEqual(self.client.get('/api/projects').json(), [])

    def test_local_and_malformed_plans(self):
        with Session(engine) as db:
            project = Project(title='Paper', source_filename='a.pdf', stored_filename='a.pdf', status='ready')
            db.add(project)
            db.flush()
            chapters = [Chapter(project_id=project.id, index=i, title=f'Part {i}', text=f'Private paragraph {i}',
                                start_page=i + 1, end_page=i + 1) for i in range(5)]
            db.add_all(chapters)
            db.commit()
            pid = project.id
            with patch.object(llm_client, 'chat_completion_text', return_value='{"sessions":[{"chapters":[1,1]}]}') as model:
                _, items = planner.generate_plan(db, project, chapters, local=False)
                model.assert_called_once()
                self.assertNotIn('Private paragraph', str(model.call_args))
                self.assertEqual([i for item in items for i in item.chapter_indexes], list(range(5)))
        with patch.object(llm_client, 'chat_completion_text') as model:
            result = self.client.post(f'/api/projects/{pid}/plan', json={})
            self.assertEqual(result.status_code, 200)
            session = self.client.post(f'/api/sessions/project/{pid}', json={}).json()
            model.assert_not_called()
        self.assertIn('Private paragraph 1', session['chapter']['text'])
        self.assertEqual(session['chapter']['end_page'], 2)
        self.client.post(f"/api/sessions/{session['id']}/complete")
        stats = self.client.get('/api/progress').json()['totals']
        self.assertEqual((stats['chapters_done'], stats['objectives_total'], stats['objectives_covered']), (2, 5, 0))
        self.client.post(f'/api/projects/{pid}/plan', json={'chunk_size': 'small'}).raise_for_status()
        updated = self.client.get('/api/progress').json()['totals']
        self.assertEqual(updated['chapters_done'], 0)
        self.assertEqual(updated['objectives_total'], 5)
        self.assertEqual(updated['sessions_completed'], 1)

    def test_long_plan_uses_bounded_batches_without_losing_the_tail(self):
        with Session(engine) as db:
            project = Project(title='Large book', source_filename='book.pdf', stored_filename='book.pdf',
                              status='ready', outline=[{'page': i, 'title': f'{i} ' + 'x' * 110}
                                                       for i in range(1, 331)])
            db.add(project)
            db.flush()
            chapters = [Chapter(project_id=project.id, index=i, title=f'Part {i}',
                                text='Private body ' * 1000, start_page=10*i+1, end_page=10*i+10)
                        for i in range(33)]
            db.add_all(chapters)
            db.commit()
            first = [{'title': f'Session {i}', 'chapters': [i, i+1]} for i in range(0, 16, 2)]
            last = [{'title': 'Last chapter', 'chapters': [32], 'page_end': 9876}]
            replies = [json.dumps({'sessions': first}), 'malformed', json.dumps({'sessions': last})]
            with patch.object(llm_client, 'chat_completion_text', side_effect=replies) as model:
                _, items = planner.generate_plan(db, project, chapters, local=False)
            self.assertEqual(model.call_count, 3)
            for call in model.call_args_list:
                prompt = call.args[0][-1]['content']
                self.assertNotIn('Private body', prompt)
                self.assertLess(len(prompt), 3700)
            self.assertEqual([i for item in items for i in item.chapter_indexes], list(range(33)))
            self.assertEqual((items[-1].title, items[-1].page_end), ('Last chapter', 330))

    def test_anki(self):
        p = self.topic()
        cid = p['chapters'][0]['id']
        card = {'front': 'Is x < 5?', 'back': 'A\nB & C'}
        with patch.object(llm_client, 'chat_completion_text', return_value=json.dumps({'cards': [card]})):
            self.assertEqual(self.client.post(f'/api/anki/draft/{cid}').json(), [card])
        with patch('httpx.Client.post') as post:
            # Use the actual FastAPI request dispatcher, mock only the outgoing HTTP transport.
            post.return_value.json.side_effect = [{'result': 123, 'error': None}, {'result': [12, None], 'error': None}]
            r = self.client.request('POST', '/api/anki/send', json={'deck': 'Study', 'cards': [card, card]})
            self.assertEqual(r.json(), {'added': 1, 'skipped': 1})
            self.assertEqual(post.call_args.args[0], 'http://127.0.0.1:8765')
            fields = post.call_args.kwargs['json']['params']['notes'][0]['fields']
            self.assertEqual(fields, {'Front': 'Is x &lt; 5?', 'Back': 'A<br>B &amp; C'})
        self.assertEqual(self.client.post('/api/anki/send', json={'deck': '', 'cards': []}).status_code, 422)

    def test_context_limit_in_both_paths(self):
        self.assertEqual(self.client.put('/api/settings', json={'context_chars':2000}).json()['context_chars'], 2000)
        c = Chapter(project_id=1, title='Reading', start_page=1, end_page=3, index=0, text='start ' + 'x ' * 6000 + 'end')
        state = socratic.DialogueState(1, 1, 1, 1, 6, ['Goal'], [], [], chapter_ids=[1, 2], context_chars=2000)
        with patch.object(socratic, 'retrieved_context', return_value=[]) as retrieve:
            excerpt, _ = socratic.build_context(state, c, student_message='How?')
            self.assertLessEqual(len(excerpt), 2000)
            self.assertIn('end', excerpt)
            self.assertEqual(retrieve.call_args.kwargs['chapter_ids'], [1, 2])
        from app.services.vectorstore import RetrievedChunk
        hit = RetrievedChunk(text=c.text, chapter_id=1, chapter_title=c.title, page_start=1, page_end=3, score=1)
        with patch.object(socratic, 'retrieved_context', return_value=[hit]):
            excerpt, _ = socratic.build_context(state, c, student_message='How?')
            self.assertEqual(len(excerpt), 2000)

    def test_mineru_setup_and_repair_progress(self):
        phases = []

        def run(command, env, timeout):
            stage = self.client.get('/api/settings/mineru/progress').json()
            self.assertTrue(stage['active'])
            phases.append(stage['phase'])
            if 'venv' in command:
                self.assertEqual(self.client.post('/api/settings/runtime/location', json={'path': ''}).status_code, 409)
                with self.assertRaisesRegex(RuntimeError, 'already running'):
                    mineru.install()
            return ''

        with patch.object(mineru, '_uv', return_value='uv'), patch.object(mineru, 'run', side_effect=run), \
             patch.object(mineru, 'probe', side_effect=[(False, 'broken'), (True, 'fixed')]):
            self.assertEqual(mineru.install(), 'fixed')
            self.assertTrue(any('Repairing' in phase for phase in phases))
        self.assertFalse(mineru.progress()['active'])
        with patch.object(mineru, '_uv', side_effect=RuntimeError('test error')):
            self.assertEqual(self.client.post('/api/settings/mineru/install').status_code, 502)
        self.assertFalse(mineru.progress()['active'])

    def test_upgrade_preserves_the_previous_extractor_directory_once(self):
        from sqlalchemy import create_engine, text
        from app.core.migrations import apply_migrations

        previous = create_engine('sqlite://')
        self.addCleanup(previous.dispose)
        with previous.begin() as conn:
            conn.execute(text('CREATE TABLE app_settings (extractor VARCHAR, extractor_model_path VARCHAR)'))
            conn.execute(text("INSERT INTO app_settings VALUES ('mineru', 'my-mineru'), ('docling', 'my-docling')"))
        apply_migrations(previous)
        apply_migrations(previous)
        with previous.connect() as conn:
            rows = conn.execute(text('SELECT extractor_model_path, mineru_model_path, context_chars '
                                     'FROM app_settings ORDER BY extractor')).all()
        self.assertEqual(rows, [('my-docling', '', None), ('', 'my-mineru', None)])

    def test_saved_paths_and_upload_override(self):
        config = {'extractor': 'docling', 'extractor_model_path': str(root / 'docling'),
                  'mineru_model_path': str(root / 'mineru'), 'vector_search_enabled': False}
        self.assertEqual(self.client.put('/api/settings', json=config).status_code, 200)
        with Session(engine) as db:
            self.assertEqual(settings.extraction_config(db).model_path, str(root / 'docling'))
            self.assertEqual(settings.extraction_config(db, 'mineru').model_path, str(root / 'mineru'))
        from app.services import extraction
        import fitz
        with fitz.open() as pdf:
            pdf.new_page().insert_text((70, 70), 'One sentence.')
            content = pdf.tobytes()
        for extra, expected in [({}, str(root / 'mineru')), ({'model_path': ''}, '')]:
            output = extraction.ExtractionResult(pages={1: 'One sentence.'}, extractor='mineru')
            with patch.object(extraction, 'extract', return_value=output) as parse:
                result = self.client.post('/api/projects', files={'file': ('study.pdf', content, 'application/pdf')},
                                          data={'extractor': 'mineru', 'device': 'cpu', **extra})
                self.assertEqual(result.status_code, 201, result.text)
                self.assertEqual(parse.call_args.args[1].model_path, expected)
            self.assertEqual(self.client.get('/api/settings').json()['extractor'], 'docling')
            pid = result.json()['id']
            note = root / 'storage' / 'projects' / str(pid) / 'personal-notes.txt'
            note.write_text('keep me')
            self.assertEqual(self.client.delete(f'/api/projects/{pid}').status_code, 204)
            self.assertEqual(note.read_text(), 'keep me')
            self.assertFalse((note.parent / 'document.pdf').exists())

    def test_probe_rejects_non_mineru_interpreter(self):
        with patch.object(mineru, 'run', side_effect=RuntimeError('missing parser')):
            self.assertFalse(mineru.probe(sys.executable, refresh=True)[0])
        self.assertFalse(mineru.probe(str(root))[0])


if __name__ == '__main__':
    try:
        unittest.main()
    finally:
        engine.dispose()
        work.cleanup()
