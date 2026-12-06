from experiments.invoke_as import build_request


def test_build_request_uses_the_engines_location():
    engine = "projects/p/locations/us-central1/reasoningEngines/123"
    url, body = build_request(engine, "宿泊費は？")
    assert url.startswith("https://us-central1-aiplatform.googleapis.com/v1/projects/p/")
    assert url.endswith("/reasoningEngines/123:streamQuery?alt=sse")
    assert body["input"]["message"] == "宿泊費は？"
