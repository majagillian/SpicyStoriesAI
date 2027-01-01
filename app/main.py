from fastapi import FastAPI, Request, Depends, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
import os, json, shutil, uuid
from datetime import datetime
from .database import init_db, get_db, Character, Location, Project, Scene, Jewelry, Clothing
from .utils import translate_de_to_en, build_prompt, generate_filename, estimate_cost

app = FastAPI(title="SpicyStoriesAI")
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/outputs", StaticFiles(directory="outputs"), name="outputs")
templates = Jinja2Templates(directory="templates")

init_db()

@app.get("/", response_class=HTMLResponse)
async def home(request: Request, db: Session = Depends(get_db)):
    projects = db.query(Project).all()
    return templates.TemplateResponse(request=request, name="index.html", context={"projects": projects})

@app.get("/characters", response_class=HTMLResponse)
async def characters_page(request: Request, db: Session = Depends(get_db)):
    chars = db.query(Character).all()
    return templates.TemplateResponse(request=request, name="characters.html", context={"characters": chars})

@app.post("/characters/save")
async def save_character(
    name: str = Form(...),
    data: str = Form("{}"),
    db: Session = Depends(get_db)
):
    existing = db.query(Character).filter(Character.name == name).first()
    char_data = json.loads(data)
    if existing:
        existing.data = char_data
    else:
        db.add(Character(name=name, data=char_data))
    db.commit()
    return RedirectResponse("/characters", status_code=303)

@app.get("/locations", response_class=HTMLResponse)
async def locations_page(request: Request, db: Session = Depends(get_db)):
    locs = db.query(Location).all()
    return templates.TemplateResponse(request=request, name="locations.html", context={"locations": locs})

@app.post("/locations/save")
async def save_location(name: str = Form(...), description_de: str = Form(""), db: Session = Depends(get_db)):
    loc = db.query(Location).filter(Location.name == name).first()
    en = translate_de_to_en(description_de)
    if loc:
        loc.description_de = description_de
        loc.description_en = en
    else:
        db.add(Location(name=name, description_de=description_de, description_en=en))
    db.commit()
    return RedirectResponse("/locations", status_code=303)

@app.get("/project/{project_id}", response_class=HTMLResponse)
async def project_page(project_id: int, request: Request, db: Session = Depends(get_db)):
    project = db.query(Project).get(project_id)
    scenes = db.query(Scene).filter(Scene.project_id == project_id).order_by(Scene.order).all()
    characters = db.query(Character).all()
    locations = db.query(Location).all()
    jewelry = db.query(Jewelry).all()
    clothing = db.query(Clothing).all()
    return templates.TemplateResponse(
        request=request,
        name="project.html",
        context={
            "project": project,
            "scenes": scenes,
            "characters": characters,
            "locations": locations,
            "jewelry": jewelry,
            "clothing": clothing
        }
    )

@app.post("/project/create")
async def create_project(name: str = Form(...), synopsis: str = Form(""), db: Session = Depends(get_db)):
    if not db.query(Project).filter(Project.name == name).first():
        db.add(Project(name=name, synopsis=synopsis, chapters=["Kapitel 1"]))
        db.commit()
    return RedirectResponse("/", status_code=303)

@app.post("/scene/add")
async def add_scene(project_id: int = Form(...), name: str = Form("Neue Szene"), db: Session = Depends(get_db)):
    max_order = db.query(Scene).filter(Scene.project_id == project_id).count()
    scene = Scene(project_id=project_id, name=name, order=max_order, data={})
    db.add(scene)
    db.commit()
    return RedirectResponse(f"/project/{project_id}", status_code=303)

@app.post("/scene/{scene_id}/update")
async def update_scene(scene_id: int, data: str = Form("{}"), db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if scene:
        scene.data = json.loads(data)
        scene.estimated_cost = estimate_cost(
            duration=scene.data.get("duration", 5),
            resolution=scene.data.get("resolution", "720p")
        )
        db.commit()
    return JSONResponse({"ok": True, "cost": scene.estimated_cost if scene else 0})

@app.post("/scene/{scene_id}/approve")
async def approve_scene(scene_id: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if scene:
        scene.status = "approved"
        db.commit()
    return RedirectResponse(f"/project/{scene.project_id}", status_code=303)

@app.get("/gallery", response_class=HTMLResponse)
async def gallery(request: Request, db: Session = Depends(get_db)):
    scenes = db.query(Scene).filter(Scene.keyframe_path.isnot(None)).all()
    return templates.TemplateResponse(request=request, name="gallery.html", context={"scenes": scenes})

@app.get("/prompt-preview")
async def prompt_preview(scene_id: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if not scene:
        return {"prompt": ""}
    # Mock character profiles
    profiles = ["Aphrodite: long wavy blonde hair, green eyes, hourglass figure"]
    loc = ""
    prompt = build_prompt(profiles, scene.data or {}, loc)
    return {"prompt": prompt, "translated_action": translate_de_to_en(scene.data.get("action_de", "") if scene.data else "")}

# Mock generation (keine echten API-Calls)
@app.post("/scene/{scene_id}/generate-keyframe")
async def generate_keyframe(scene_id: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if not scene:
        return JSONResponse({"error": "Scene not found"}, status_code=404)
    project = db.query(Project).get(scene.project_id)
    filename = generate_filename(project.name if project else "proj", scene.name or "scene", "Keyframe")
    path = f"outputs/{filename}"
    # Platzhalter-Bild erzeugen (1x1 pixel oder kopieren)
    from PIL import Image
    img = Image.new("RGB", (512, 288), color=(80, 60, 120))
    img.save(path)
    scene.keyframe_path = path
    scene.status = "keyframe_ready"
    # Version speichern
    versions = scene.versions or []
    versions.append({"type": "keyframe", "path": path, "time": datetime.utcnow().isoformat()})
    scene.versions = versions
    db.commit()
    return {"ok": True, "path": path, "filename": filename}

@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/library", response_class=HTMLResponse)
async def library_page(request: Request, db: Session = Depends(get_db)):
    jewelry = db.query(Jewelry).all()
    clothing = db.query(Clothing).all()
    return templates.TemplateResponse(request=request, name="library.html", context={"jewelry": jewelry, "clothing": clothing})

@app.post("/library/jewelry/save")
async def save_jewelry(name: str = Form(...), type: str = Form(...), description: str = Form(""), db: Session = Depends(get_db)):
    if not db.query(Jewelry).filter(Jewelry.name == name).first():
        db.add(Jewelry(name=name, type=type, description=description))
        db.commit()
    return RedirectResponse("/library", status_code=303)

@app.post("/library/jewelry/{jid}/delete")
async def delete_jewelry(jid: int, db: Session = Depends(get_db)):
    item = db.query(Jewelry).get(jid)
    if item:
        db.delete(item)
        db.commit()
    return RedirectResponse("/library", status_code=303)

@app.post("/library/clothing/save")
async def save_clothing(name: str = Form(...), description: str = Form(""), db: Session = Depends(get_db)):
    if not db.query(Clothing).filter(Clothing.name == name).first():
        db.add(Clothing(name=name, description=description))
        db.commit()
    return RedirectResponse("/library", status_code=303)
