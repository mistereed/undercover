import subprocess


def test_sections_of_each_document(client):
    manual = client.get("/api/documents/claims_manual/sections").json()
    assert len(manual) == 14
    assert manual[8] == {"number": 9, "title": "Repeat claims"}
    wording = client.get("/api/documents/policy_wording/sections").json()
    assert len(wording) == 12
    assert wording[0] == {"number": 1, "title": "Your plan"}


def test_read_one_section(client):
    section = client.get("/api/documents/claims_manual/sections/9").json()
    assert section["title"] == "Repeat claims"
    assert section["text"].startswith("## 9. Repeat claims")
    assert "third claim within any 12 month period" in section["text"]
    assert "## 10." not in section["text"]
    last = client.get("/api/documents/policy_wording/sections/12").json()
    assert last["text"].endswith("named as a traveler on your policy record.")


def test_unknown_document_or_section_is_404(client):
    assert client.get("/api/documents/evals/sections").status_code == 404
    assert client.get("/api/documents/evals/sections/1").status_code == 404
    response = client.get("/api/documents/claims_manual/sections/15")
    assert response.status_code == 404
    assert response.json()["detail"] == "No section 15 in claims_manual"


def test_instructions_for_the_queue_and_a_claim(client):
    instructions = client.get("/api/instructions").json()
    assert "running the claims queue" in instructions["queue"]
    assert "working one claim" in instructions["claim"]
    assert "read_section" in instructions["claim"]


def test_instructions_never_draw_on_the_evals():
    found = subprocess.run(
        ["grep", "-rn", "evals", "backend/instructions"],  # noqa: S607
        capture_output=True,
        check=False,
    )
    assert found.stdout == b""
