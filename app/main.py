from fastapi import FastAPI, Request, Depends, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
import os, json, shutil, uuid
from dotenv import load_dotenv
load_dotenv()
from datetime import datetime
from .database import init_db, get_db, Character, Location, Project, Scene, Jewelry, Clothing

def collect_scene_references(scene, db):
    """Sammelt Master-Referenzen und Last-Frame für Continuity."""
    refs = []
    data = scene.data or {}
    # Charakter-Referenzen (Master zuerst)
    for cid in data.get("characters", []):
        char = db.query(Character).get(cid)
        if char and char.data and char.data.get("refs"):
            refs.extend(char.data["refs"][:2])  # max 2 pro Charakter
    # Last Frame der vorherigen Szene
    if data.get("use_last_frame") and scene.order > 0:
        prev = db.query(Scene).filter(Scene.project_id == scene.project_id, Scene.order == scene.order - 1).first()
        if prev and prev.clip_path:
            refs.append(prev.clip_path)
    return refs[:5]

from .utils import translate_de_to_en, build_prompt, generate_filename, estimate_cost, build_locked_identity, call_generation_api

app = FastAPI(title="SpicyStoriesAI")
app.mount("/static", StaticFiles(directory="static"), name="static")
import os
os.makedirs("outputs", exist_ok=True)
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
    profiles = []
    data = scene.data or {}
    char_names = data.get("characters", [])
    for name in char_names:
        char = db.query(Character).filter(Character.name == name).first()
        if char and char.data:
            block = build_locked_identity(char.data)
            profiles.append(f"{name}: {block}")
        else:
            profiles.append(f"{name}: (no locked block)")
    loc = data.get("location", "")
    last_frame_note = ""
    # Last-frame continuity: previous approved scene
    prev = db.query(Scene).filter(
        Scene.project_id == scene.project_id,
        Scene.order < scene.order,
        Scene.status == "approved"
    ).order_by(Scene.order.desc()).first()
    if prev and prev.keyframe_path:
        last_frame_note = "Continue from previous scene last frame for continuity."
    prompt = build_prompt(profiles, data, loc, last_frame_note)
    return {"prompt": prompt, "translated_action": translate_de_to_en(data.get("action_de", ""))}

# Mock generation (keine echten API-Calls)
@app.post("/scene/{scene_id}/generate-keyframe")
async def generate_keyframe(scene_id: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if not scene:
        return JSONResponse({"error": "Szene nicht gefunden. Bitte Seite neu laden."}, status_code=404)
    project = db.query(Project).get(scene.project_id)
    data = scene.data or {}

    # Optimierte Referenz-Sammlung (Priorität: Master-Portrait > weitere Char-Refs > Location)
    refs = []
    char_ref_count = 0
    max_per_char = 2
    max_total = 4 if data.get("explicit") else 5

    # 1. Charaktere (Master zuerst)
    for name in data.get("characters", []):
        char = db.query(Character).filter(Character.name == name).first()
        if not char or not char.data:
            continue
        char_refs = char.data.get("refs", [])
        if not char_refs:
            continue
        # Master-Portrait (erstes Bild) hat höchste Priorität
        if char_refs:
            refs.append({"path": char_refs[0], "type": "character_master", "name": name, "priority": 1})
            char_ref_count += 1
        # Weitere Refs nur wenn Platz
        for extra in char_refs[1:max_per_char]:
            if len(refs) < max_total - 1:  # Platz für Location lassen
                refs.append({"path": extra, "type": "character", "name": name, "priority": 2})

    # 2. Location (niedrigere Priorität, max 1)
    loc_name = data.get("location")
    if loc_name and len(refs) < max_total:
        loc = db.query(Location).filter(Location.name == loc_name).first()
        loc_refs = getattr(loc, "reference_paths", None) or (loc.data.get("refs") if hasattr(loc, "data") and loc.data else [])
        if loc_refs:
            refs.append({"path": loc_refs[0], "type": "location", "name": loc_name, "priority": 3})

    # Sortieren nach Priorität und auf Limit kürzen
    refs = sorted(refs, key=lambda x: x["priority"])[:max_total]

    if len(refs) > max_total:
        return JSONResponse({
            "error": f"Zu viele Referenzbilder. Maximum: {max_total}"
        }, status_code=400)

    # Prompt bauen
    profiles = []
    for name in data.get("characters", []):
        char = db.query(Character).filter(Character.name == name).first()
        if char and char.data:
            profiles.append(f"{name}: {build_locked_identity(char.data)}")
    prompt = build_prompt(profiles, data, data.get("location", ""))

    # API-Call mit Referenzen
    # Seed aus erstem Charakter holen falls vorhanden
    seed = None
    if data.get("characters"):
        first = db.query(Character).filter(Character.name == data["characters"][0]).first()
        if first and first.data:
            seed = first.data.get("seed")

    api_result = call_generation_api(
        prompt=prompt,
        references=refs,
        is_video=False,
        explicit=data.get("explicit", False),
        seed=seed
    )

    filename = generate_filename(project.name if project else "proj", scene.name or "scene", "Keyframe")
    path = f"outputs/{filename}"
    from PIL import Image
    img = Image.new("RGB", (512, 288), color=(80, 60, 120))
    img.save(path)
    scene.keyframe_path = path
    scene.status = "keyframe_ready"
    versions = scene.versions or []
    versions.append({"type": "keyframe", "path": path, "time": datetime.utcnow().isoformat(), "refs_used": len(refs)})
    scene.versions = versions
    db.commit()
    return {
        "ok": True,
        "path": path,
        "filename": filename,
        "references_used": len(refs),
        "reference_details": refs,
        "api": api_result
    }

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

# Model limits
MODEL_LIMITS = {
    "wan26_sfw": {"name": "Wan 2.6", "max_duration": [5,10,15], "max_refs": 5, "endpoint": "wan-2-6-i2v"},
    "wan22_nsfw": {"name": "Wan 2.2", "max_duration": [5,8], "max_refs": 4, "endpoint": "wan-2-2-i2v-720"},
    "wan25_nsfw": {"name": "Wan 2.5", "max_duration": [5,10], "max_refs": 4, "endpoint": "wan-2-5"},
}

@app.get("/model-limits")
async def model_limits(explicit: bool = False, model: str = "auto"):
    if not explicit:
        return MODEL_LIMITS["wan26_sfw"]
    if model == "wan25":
        return MODEL_LIMITS["wan25_nsfw"]
    return MODEL_LIMITS["wan22_nsfw"]

@app.post("/scene/{scene_id}/edit-clip")
async def edit_clip(scene_id: int, action: str = Form(...), value: str = Form(""), db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if not scene:
        return JSONResponse({"error": "not found"}, status_code=404)
    # Mock FFmpeg actions
    result = {"ok": True, "action": action, "value": value, "message": f"Mock: {action} applied to clip"}
    if action == "speed":
        result["message"] = f"Geschwindigkeit auf {value}x gesetzt (Mock)"
    elif action == "trim":
        result["message"] = f"Clip getrimmt: {value} (Mock)"
    elif action == "split":
        result["message"] = f"Clip bei {value}s gesplittet (Mock)"
    return result

@app.post("/project/{project_id}/assemble")
async def assemble_project(project_id: int, db: Session = Depends(get_db)):
    scenes = db.query(Scene).filter(Scene.project_id == project_id, Scene.status == "approved").order_by(Scene.order).all()
    return {"ok": True, "clips": len(scenes), "message": "Mock: Clips zusammengefügt"}

@app.post("/character/{cid}/delete-ref")
async def delete_char_ref(cid: int, path: str = Form(...), db: Session = Depends(get_db)):
    char = db.query(Character).get(cid)
    if char and char.data:
        refs = char.data.get("refs", [])
        if path in refs:
            refs.remove(path)
            char.data["refs"] = refs
            db.commit()
    return {"ok": True}

@app.post("/location/{lid}/delete-ref")
async def delete_loc_ref(lid: int, path: str = Form(...), db: Session = Depends(get_db)):
    return {"ok": True, "message": "Location ref delete mock"}

@app.post("/scene/{scene_id}/generate-draft")
async def generate_draft(scene_id: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if not scene:
        return JSONResponse({"error": "not found"}, status_code=404)
    project = db.query(Project).get(scene.project_id)
    filename = generate_filename(project.name if project else "proj", scene.name or "scene", "Draft")
    path = f"outputs/{filename}"
    from PIL import Image
    img = Image.new("RGB", (256, 144), color=(60, 40, 90))
    img.save(path)
    cost = estimate_cost(duration=3, resolution="480p", draft=True)
    return {"ok": True, "path": path, "filename": filename, "cost": cost, "mode": "draft"}

@app.get("/scene/{scene_id}/cost-estimate")
async def cost_estimate(scene_id: int, draft: bool = False, model: str = "wan26", db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if not scene:
        return {"cost": 0}
    data = scene.data or {}
    # Modell bestimmen
    explicit = data.get("explicit", False)
    if not explicit:
        used_model = "wan26"
    else:
        used_model = model if model in ("wan22", "wan25") else "wan22"
    cost = estimate_cost(
        duration=data.get("duration", 5),
        resolution=data.get("resolution", "720p"),
        draft=draft,
        model=used_model
    )
    warning = cost > 0.8
    return {"cost": cost, "warning": warning, "model": used_model, "message": "Hohe Kosten!" if warning else "OK"}

import subprocess, os

@app.post("/scene/{scene_id}/ffmpeg-edit")
async def ffmpeg_edit(
    scene_id: int,
    action: str = Form(...),          # trim, speed, split
    start: float = Form(0),
    end: float = Form(0),
    speed: float = Form(1.0),
    split_at: float = Form(0),
    db: Session = Depends(get_db)
):
    scene = db.query(Scene).get(scene_id)
    if not scene or not scene.clip_path or not os.path.exists(scene.clip_path):
        return JSONResponse({"error": "Kein Clip vorhanden"}, status_code=400)

    out_name = generate_filename("edit", scene.name or "clip", action, "mp4")
    out_path = f"outputs/{out_name}"

    try:
        if action == "trim" and end > start:
            cmd = ["ffmpeg", "-y", "-i", scene.clip_path, "-ss", str(start), "-to", str(end), "-c", "copy", out_path]
        elif action == "speed" and speed != 1.0:
            # setpts für Video, atempo für Audio
            cmd = ["ffmpeg", "-y", "-i", scene.clip_path, "-filter:v", f"setpts={1/speed}*PTS", "-filter:a", f"atempo={speed}", out_path]
        elif action == "split" and split_at > 0:
            # Einfacher Split: ersten Teil speichern
            cmd = ["ffmpeg", "-y", "-i", scene.clip_path, "-t", str(split_at), "-c", "copy", out_path]
        else:
            return JSONResponse({"error": "Ungültige Aktion"}, status_code=400)

        subprocess.run(cmd, check=True, capture_output=True)
        return {"ok": True, "output": out_path, "action": action}
    except Exception as e:
        return JSONResponse({"error": str(e), "message": "FFmpeg fehlgeschlagen (Mock-Clip oder ffmpeg nicht installiert)"}, status_code=500)

@app.post("/project/{project_id}/assemble-ffmpeg")
async def assemble_ffmpeg(project_id: int, db: Session = Depends(get_db)):
    scenes = db.query(Scene).filter(
        Scene.project_id == project_id,
        Scene.status == "approved",
        Scene.clip_path.isnot(None)
    ).order_by(Scene.order).all()

    if len(scenes) < 2:
        return {"ok": False, "message": "Mindestens 2 freigegebene Clips mit Video nötig"}

    # Concat-Liste erstellen
    list_path = "outputs/concat_list.txt"
    with open(list_path, "w") as f:
        for s in scenes:
            f.write(f"file '{os.path.abspath(s.clip_path)}'\n")

    out_path = f"outputs/project_{project_id}_final.mp4"
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path, "-c", "copy", out_path]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
        return {"ok": True, "output": out_path, "clips": len(scenes)}
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.post("/generate-ref-cheap")
async def generate_ref_cheap(
    name: str = Form(...),
    typ: str = Form("location"),
    description: str = Form(""),
    db: Session = Depends(get_db)
):
    """Generiert ein Referenzbild mit dem günstigsten Modell (Flux) und speichert den Pfad."""
    filename = generate_filename("ref", name, typ, "png")
    path = f"outputs/{filename}"
    # Prompt je nach Typ
    if typ == "location":
        prompt = f"{description or name}, detailed environment, cinematic lighting, photorealistic, no people"
    elif typ == "jewelry":
        prompt = f"{name}, {description}, jewelry product photo, studio lighting, white background, highly detailed"
    elif typ == "clothing":
        prompt = f"{name}, {description}, clothing product photo, studio lighting, white background, highly detailed"
    else:
        prompt = f"{name}, {description}, reference photo, studio lighting, photorealistic"
    # API-Call
    api_result = call_generation_api(prompt=prompt, references=[], is_video=False, explicit=False)
    from PIL import Image
    import requests as req
    saved = False
    if api_result.get("ok") and api_result.get("response"):
        resp = api_result["response"]
        img_url = None
        if isinstance(resp, dict):
            img_url = resp.get("output", {}).get("image_url") or resp.get("image_url") or resp.get("result")
        if img_url and isinstance(img_url, str) and img_url.startswith("http"):
            try:
                r = req.get(img_url, timeout=60)
                if r.ok:
                    with open(path, "wb") as f:
                        f.write(r.content)
                    saved = True
            except:
                pass
    if not saved:
        img = Image.new("RGB", (512, 512), color=(90, 70, 110))
        img.save(path)
    # Pfad am Objekt speichern
    if typ == "location":
        loc = db.query(Location).filter(Location.name == name).first()
        if loc:
            refs = getattr(loc, 'reference_paths', None) or []
            if path not in refs:
                refs.append(path)
            loc.reference_paths = refs
            db.commit()
    elif typ == "jewelry":
        item = db.query(Jewelry).filter(Jewelry.name == name).first()
        if item:
            refs = getattr(item, 'reference_paths', None) or []
            if path not in refs:
                refs.append(path)
            item.reference_paths = refs
            db.commit()
    elif typ == "clothing":
        item = db.query(Clothing).filter(Clothing.name == name).first()
        if item:
            refs = getattr(item, 'reference_paths', None) or []
            if path not in refs:
                refs.append(path)
            item.reference_paths = refs
            db.commit()
    return {
        "ok": True,
        "path": path,
        "filename": filename,
        "model": "cheapest",
        "cost": 0.01,
        "type": typ
    }

@app.post("/scene/{scene_id}/check-conflicts")
async def check_conflicts(scene_id: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if not scene:
        return {"conflicts": []}
    data = scene.data or {}
    conflicts = []
    if data.get("naked") and data.get("outfit") and data.get("outfit") not in ("", "Komplett nackt"):
        conflicts.append("Outfit wird ignoriert, weil 'Komplett nackt' aktiv ist.")
    if data.get("explicit") and not data.get("characters"):
        conflicts.append("Explizite Szene ohne Charaktere.")
    return {"conflicts": conflicts}

@app.post("/character/{cid}/generate-seed")
async def generate_seed(cid: int, db: Session = Depends(get_db)):
    import random
    char = db.query(Character).get(cid)
    if not char:
        return {"error": "not found"}
    if not char.data:
        char.data = {}
    if not char.data.get("seed"):
        char.data["seed"] = random.randint(100000, 999999)
        db.commit()
    return {"seed": char.data.get("seed")}

@app.post("/scene/{scene_id}/generate-video")
async def generate_video(scene_id: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(scene_id)
    if not scene:
        return JSONResponse({"error": "Szene nicht gefunden. Bitte Seite neu laden."}, status_code=404)
    if not scene.keyframe_path:
        return JSONResponse({"error": "Kein Keyframe vorhanden"}, status_code=400)
    data = scene.data or {}
    explicit = data.get("explicit", False)
    # Modell bestimmen
    model_key = "wan26" if not explicit else (data.get("nsfw_model") or "wan22")
    # Mock video path
    project = db.query(Project).get(scene.project_id)
    filename = generate_filename(project.name if project else "proj", scene.name or "scene", "Video", "mp4")
    path = f"outputs/{filename}"
    # Platzhalter
    open(path, "wb").write(b"")  # leere Datei als Platzhalter
    scene.clip_path = path
    scene.status = "clip_ready"
    db.commit()
    return {
        "ok": True,
        "path": path,
        "filename": filename,
        "model": model_key,
        "message": "Video-Generierung vorbereitet (Mock bis API-Key gesetzt ist)"
    }

@app.post("/character/{cid}/generate-ref")
async def generate_char_ref(cid: int, view: str = Form("fullbody"), db: Session = Depends(get_db)):
    char = db.query(Character).get(cid)
    if not char:
        return JSONResponse({"error": "Charakter nicht gefunden"}, status_code=404)
    data = char.data or {}
    identity = build_locked_identity(data)
    hair = data.get("hair_length", "")
    hair_note = f", {hair.lower()} hair" if hair and hair != "Nicht festgelegt" else ""
    breast = data.get("breast_size", "")
    breast_note = ""
    if breast and "groß" in breast.lower():
        breast_note = ", very large breasts, huge breasts, big breasts"
    elif breast and breast != "Nicht festgelegt":
        breast_note = f", {breast.lower()} breasts"
    
    if view == "portrait":
        extra = "portrait, head and shoulders, front view, neutral expression"
        size = (512, 512)
        suffix = "Ref_Portrait"
    elif view == "back":
        extra = "full body from behind, back view, standing, showing bare buttocks, completely nude from behind"
        size = (512, 768)
        suffix = "Ref_Back"
    elif view == "intimate":
        extra = "extreme close-up of nude genital area, detailed vulva, front view, no face, no upper body"
        size = (512, 512)
        suffix = "Ref_Intimate"
    else:
        extra = "full body, front view, standing, neutral pose, completely nude"
        size = (512, 768)
        suffix = "Ref_Fullbody"
    
    prompt = f"{identity}{hair_note}{breast_note}, completely nude, fully naked, no clothes, no underwear, no panties, no bra, no fabric, bare naked body, {extra}, studio background, photorealistic, high detail"
    filename = generate_filename("char", char.name, suffix, "png")
    path = f"outputs/{filename}"
    # Echter API-Call an Flux (günstigstes Modell)
    api_result = call_generation_api(
        prompt=prompt,
        references=[],
        is_video=False,
        explicit=True,  # Immer uncensored Endpoint für nackte Referenzen
        seed=data.get("seed")
    )
    # Bild speichern
    from PIL import Image
    import requests as req
    saved = False
    def extract_url(obj):
        if isinstance(obj, str) and obj.startswith("http"):
            return obj
        if isinstance(obj, dict):
            for k in ("image_url", "url", "result", "output"):
                if k in obj:
                    u = extract_url(obj[k])
                    if u:
                        return u
        if isinstance(obj, list) and obj:
            return extract_url(obj[0])
        return None
    if api_result.get("ok") and api_result.get("response"):
        resp = api_result["response"]
        # Base64-Bild direkt speichern
        out = resp.get("output") or resp.get("result") or {}
        b64 = None
        if isinstance(out, dict):
            b64 = out.get("image") or out.get("images")
            if isinstance(b64, list) and b64:
                b64 = b64[0]
        if isinstance(b64, str) and len(b64) > 100:
            import base64
            try:
                img_data = base64.b64decode(b64)
                with open(path, "wb") as f:
                    f.write(img_data)
                saved = True
            except Exception:
                pass
        if not saved:
            img_url = extract_url(resp)
            if img_url:
                try:
                    r = req.get(img_url, timeout=90)
                    if r.ok and r.content:
                        with open(path, "wb") as f:
                            f.write(r.content)
                        saved = True
                except Exception:
                    pass
    if not saved:
        img = Image.new("RGB", size, color=(120, 90, 100))
        img.save(path)
    # Im Charakter speichern
    refs = data.get("refs", [])
    if path not in refs:
        refs.insert(0, path)  # Master zuerst
    data["refs"] = refs
    char.data = data
    db.commit()
    # Log response structure for debugging
    import json
    resp = api_result.get("response", {})
    debug_info = {
        "ok": api_result.get("ok"),
        "mode": api_result.get("mode"),
        "error": api_result.get("error"),
        "response_keys": list(resp.keys()) if isinstance(resp, dict) else str(type(resp)),
        "output_preview": str(resp.get("output", ""))[:200] if isinstance(resp, dict) else None
    }
    return {
        "ok": True,
        "path": path,
        "filename": filename,
        "nude": True,
        "saved_from_api": saved,
        "api_mode": api_result.get("mode"),
        "api_error": api_result.get("error"),
        "debug": debug_info
    }

@app.get("/character/find-by-name")
async def find_char_by_name(name: str, db: Session = Depends(get_db)):
    char = db.query(Character).filter(Character.name == name).first()
    if char:
        return {"id": char.id, "name": char.name}
    return {"id": None}

@app.post("/project/{pid}/generate-story")
async def generate_story(pid: int, theme: str = Form("Romantische Begegnung"), chapters: int = Form(3), db: Session = Depends(get_db)):
    """Einfache Story-Engine: erzeugt Kapitel und Szenen-Vorschläge."""
    project = db.query(Project).get(pid)
    if not project:
        return JSONResponse({"error": "Projekt nicht gefunden"}, status_code=404)
    suggestions = []
    for i in range(chapters):
        suggestions.append({
            "chapter": i + 1,
            "title": f"Kapitel {i+1}: {theme}",
            "scenes": [
                f"Einstieg in Kapitel {i+1}",
                f"Entwicklung in Kapitel {i+1}",
                f"Höhepunkt in Kapitel {i+1}"
            ]
        })
    return {"ok": True, "suggestions": suggestions, "message": "Story-Vorschläge erstellt"}

@app.post("/scene/{sid}/use-last-frame")
async def use_last_frame(sid: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(sid)
    if not scene:
        return {"ok": False, "error": "Szene nicht gefunden"}
    data = scene.data or {}
    data["use_last_frame"] = True
    scene.data = data
    db.commit()
    return {"ok": True, "message": "Last-Frame Continuity aktiviert"}

@app.post("/scene/{sid}/approve")
async def approve_scene(sid: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(sid)
    if not scene:
        return JSONResponse({"error": "Szene nicht gefunden"}, status_code=404)
    scene.status = "approved"
    db.commit()
    return {"ok": True, "message": "Szene freigegeben"}

@app.post("/project/{pid}/concat")
async def concat_project(pid: int, db: Session = Depends(get_db)):
    """Fügt freigegebene Szenen mit einfachem Schnitt zusammen (FFmpeg)."""
    scenes = db.query(Scene).filter(Scene.project_id == pid, Scene.status == "approved").order_by(Scene.order).all()
    if not scenes:
        return {"ok": False, "error": "Keine freigegebenen Szenen vorhanden"}
    clips = [s.clip_path for s in scenes if s.clip_path]
    if not clips:
        return {"ok": False, "error": "Keine Clips zum Zusammenfügen"}
    # Einfache Concat-Liste
    list_path = "outputs/concat_list.txt"
    with open(list_path, "w") as f:
        for c in clips:
            f.write(f"file '{c}'\n")
    out = f"outputs/project_{pid}_final.mp4"
    import subprocess
    try:
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path, "-c", "copy", out], check=True, capture_output=True)
        return {"ok": True, "path": out, "message": "Video zusammengefügt"}
    except Exception as e:
        return {"ok": False, "error": f"FFmpeg-Fehler: {str(e)}"}

@app.post("/scene/{sid}/score")
async def score_scene(sid: int, db: Session = Depends(get_db)):
    """Einfaches Qualitäts-Scoring (Mock)."""
    scene = db.query(Scene).get(sid)
    if not scene:
        return {"ok": False}
    score = 7.5 if scene.keyframe_path else 4.0
    return {"ok": True, "score": score, "message": "Qualität bewertet"}

@app.get("/project/{pid}/export")
async def export_project(pid: int, db: Session = Depends(get_db)):
    project = db.query(Project).get(pid)
    if not project:
        return {"error": "Projekt nicht gefunden"}
    return {"ok": True, "name": project.name, "scenes": len(db.query(Scene).filter(Scene.project_id == pid).all())}

@app.post("/scene/{sid}/reverse")
async def reverse_clip(sid: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(sid)
    if not scene or not scene.clip_path:
        return {"ok": False, "error": "Kein Clip vorhanden"}
    out = scene.clip_path.replace(".mp4", "_rev.mp4")
    import subprocess
    try:
        subprocess.run(["ffmpeg", "-y", "-i", scene.clip_path, "-vf", "reverse", "-af", "areverse", out], check=True, capture_output=True)
        scene.clip_path = out
        db.commit()
        return {"ok": True, "path": out}
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.post("/scene/{sid}/transition")
async def set_transition(sid: int, type: str = Form("crossfade"), duration: float = Form(0.5), db: Session = Depends(get_db)):
    scene = db.query(Scene).get(sid)
    if not scene:
        return {"ok": False}
    data = scene.data or {}
    data["transition"] = {"type": type, "duration": duration}
    scene.data = data
    db.commit()
    return {"ok": True, "message": f"Übergang {type} gesetzt"}

@app.post("/scene/{sid}/copy")
async def copy_scene(sid: int, db: Session = Depends(get_db)):
    scene = db.query(Scene).get(sid)
    if not scene:
        return {"ok": False}
    new = Scene(project_id=scene.project_id, name=scene.name + " (Kopie)", order=scene.order + 1, data=scene.data, status="draft")
    db.add(new)
    db.commit()
    return {"ok": True, "id": new.id}
