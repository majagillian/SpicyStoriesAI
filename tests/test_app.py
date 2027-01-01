import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.database import init_db, SessionLocal, Character, Project, Scene
import os, shutil

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_db():
    if os.path.exists("data/spicy.db"):
        os.remove("data/spicy.db")
    init_db()
    yield
    # cleanup

def test_home():
    r = client.get("/")
    assert r.status_code == 200
    assert "Projekte" in r.text

def test_create_project_and_scene():
    r = client.post("/project/create", data={"name": "TestProjekt", "synopsis": "Test"})
    assert r.status_code == 303
    r = client.get("/")
    assert "TestProjekt" in r.text

def test_character_save_and_load():
    data = {"gender": "Weiblich", "seed": "12345", "hair": "lang blond"}
    r = client.post("/characters/save", data={"name": "TestChar", "data": str(data).replace("'", '"')})
    assert r.status_code == 303
    r = client.get("/characters")
    assert "TestChar" in r.text

def test_prompt_translation():
    from app.utils import translate_de_to_en, build_prompt
    assert "close" in translate_de_to_en("sie stehen nah beieinander")
    prompt = build_prompt(["Char A"], {"action_de": "langsam", "naked": True})
    assert "completely nude" in prompt
    assert "slowly" in prompt.lower() or "langsam" not in prompt

def test_keyframe_mock_generation():
    # Projekt + Szene anlegen
    client.post("/project/create", data={"name": "KFTest"})
    db = SessionLocal()
    proj = db.query(Project).filter(Project.name == "KFTest").first()
    scene = Scene(project_id=proj.id, name="Szene1", order=0, data={})
    db.add(scene)
    db.commit()
    sid = scene.id
    db.close()
    r = client.post(f"/scene/{sid}/generate-keyframe")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert "Keyframe" in r.json()["filename"]

def test_health():
    r = client.get("/health")
    assert r.json()["status"] == "ok"
