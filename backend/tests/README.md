# Backend tests

Run from `backend/`:

```bash
.venv/Scripts/python.exe tests/test_app_boot.py       # app boots, all routes exist
.venv/Scripts/python.exe tests/test_socratic_markers.py # marker protocol (no LLM needed)
.venv/Scripts/python.exe tests/test_api_flow.py        # full flow against a stub LLM
.venv/Scripts/python.exe tests/test_api_flow_real_llm.py  # full flow against a real LLM
.venv/Scripts/python.exe tests/test_parser_smoke.py    # parse a PDF, print the structure
```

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
