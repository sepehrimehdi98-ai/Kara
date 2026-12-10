import json

import httpx

from app.ai import sample_analysis, verified_models


def test_catalog_requires_explicit_free_pricing_and_prevents_paid_router():
    catalog = {"data": [
        {"id": "vendor/expensive:free", "pricing": {"prompt": "0", "completion": "0", "request": "0.001"}},
        {"id": "vendor/missing:free", "pricing": {"prompt": "0"}},
        {"id": "vendor/malformed:free", "pricing": {"prompt": "unknown", "completion": "0"}},
        {"id": "vendor/no-tag", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "openrouter/free", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "vendor/safe:free", "pricing": {"prompt": "0", "completion": "0", "request": "0"}},
    ]}
    assert verified_models(catalog) == ["vendor/safe:free"]


def test_verified_free_fallback_and_validates_evidence():
    models = ["vendor/a:free", "vendor/b:free", "vendor/c:free"]
    calls = []

    def respond(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": [
                {"id": model, "pricing": {"prompt": "0", "completion": "0"}} for model in models
            ]})
        body = json.loads(request.content)
        assert body["provider"]["allow_fallbacks"] is False
        assert "models" not in body
        calls.append(body["model"])
        if body["model"] == models[0]:
            return httpx.Response(429)
        content = {"interpretation": "Revenue declined.", "actions": ["Review sales mix."],
                   "evidence_ids": ["unknown" if body["model"] == models[1] else "sample-revenue"]}
        return httpx.Response(200, json={
            "model": body["model"], "choices": [{"message": {"content": json.dumps(content)}}],
        })

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        response = sample_analysis(client, "test-key", "revenue")
    assert calls == models
    assert response.status == "available"
    assert list(response.evidence) == ["sample-revenue"]


def test_catalog_outage_returns_degraded_result_without_inference():
    def respond(request):
        assert request.method == "GET"
        return httpx.Response(503)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert sample_analysis(client, "test-key", "overview").status == "unavailable"
