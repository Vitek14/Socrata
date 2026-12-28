# Backend tests

Run from `backend/`:

```bash
.venv/Scripts/python.exe tests/test_app_boot.py       # app boots, all routes exist
.venv/Scripts/python.exe tests/test_socratic_markers.py # marker protocol (no LLM needed)
.venv/Scripts/python.exe tests/test_api_flow.py        # full flow against a stub LLM
.venv/Scripts/python.exe tests/test_api_flow_real_llm.py  # full flow against a real LLM
.venv/Scripts/python.exe tests/test_parser_smoke.py    # parse a PDF, print the structure
.venv/Scripts/python.exe tests/test_study_flow.py      # offline topic, local plan, progress and mocked AnkiConnect
.venv/Scripts/python.exe tests/test_page_integrity.py  # generated 240-page PDF, bookmarks, blank pages
.venv/Scripts/python.exe tests/test_page_integrity.py --mineru --docling  # optional real 120-page runs; downloads models
.venv/Scripts/python.exe tests/test_page_integrity.py --scan cpu  # optional MinerU OCR; no PDF text layer to rescue missing text
```

The optional MinerU tests use the configured interpreter or a managed install
under `SOCRATA_LIBRARY_DIR`. `--scan cuda` requests GPU acceleration from the
ONNX runtime, not a particular provider. `--scan auto` lets MinerU choose.
First use can download additional models for OCR or for a different device.

`test_api_flow.py` starts `tests/stub_llm.py`, an OpenAI-compatible server that
answers with canned replies, so the whole API can be exercised without a model.

`test_api_flow_real_llm.py` points at a real provider. It reads:

| Variable | Default |
| --- | --- |
| `TEST_LLM_BASE_URL` | `http://127.0.0.1:8080/v1` |
| `TEST_LLM_API_KEY` | *(empty)* |
| `TEST_LLM_MODEL` | `local-model` |

For a local llama.cpp server:

```bash
TEST_LLM_BASE_URL=http://127.0.0.1:8080/v1 \
  .venv/Scripts/python.exe tests/test_api_flow_real_llm.py
```

The PDF used by the tests is `backend/testdata/attention.pdf`
("Attention Is All You Need", Vaswani et al., arXiv:1706.03762).
