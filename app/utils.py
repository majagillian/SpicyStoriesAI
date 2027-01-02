# Simple DE->EN translation map (erweiterbar)
# In Produktion besser ein LLM oder deep-translator nutzen
TRANSLATION_MAP = {
    "sie stehen nah beieinander": "they stand close together",
    "blicken sich an": "looking at each other",
    "intensiv": "intensely",
    "langsam": "slowly",
    "sanft": "gently",
    "nackt": "completely nude, fully naked, no clothing, no underwear",
    "strand": "beach",
    "sonnenuntergang": "sunset",
    # weitere Begriffe hier ergänzen
}

def translate_de_to_en(text: str) -> str:
    if not text:
        return ""
    result = text
    for de, en in sorted(TRANSLATION_MAP.items(), key=lambda x: -len(x[0])):
        result = result.replace(de, en).replace(de.capitalize(), en)
    return result

def build_locked_identity(char_data: dict) -> str:
    """Erzeugt einen kurzen, festen Identity-Block aus Charakterdaten."""
    if not char_data:
        return ""
    parts = []
    if char_data.get("hair_free") or char_data.get("hair_color"):
        parts.append(f"{char_data.get('hair_color','')} {char_data.get('hair_free','')} hair".strip())
    if char_data.get("eye_color"):
        parts.append(f"{char_data.get('eye_color')} eyes")
    if char_data.get("face_shape"):
        parts.append(f"{char_data.get('face_shape')} face")
    if char_data.get("body_type"):
        parts.append(f"{char_data.get('body_type')} figure")
    if char_data.get("features"):
        parts.append(char_data.get("features"))
    seed = char_data.get("seed")
    block = ", ".join([p for p in parts if p])
    if seed:
        block += f" (seed {seed})"
    return block[:180]  # kurz halten

def build_prompt(character_profiles: list, scene_data: dict, location_desc: str = "", last_frame_note: str = "") -> str:
    chars = "\n".join(character_profiles)
    action = translate_de_to_en(scene_data.get("action_de", ""))
    camera = scene_data.get("camera") or scene_data.get("camera_free") or "medium shot"
    lighting = scene_data.get("lighting") or "cinematic lighting"
    style = scene_data.get("style") or "photorealistic, cinematic, natural skin texture"
    negative = scene_data.get("negative", "deformed, bad anatomy, inconsistent face, blurry, watermark, extra limbs")
    
    naked_note = ""
    if scene_data.get("naked") or str(scene_data.get("outfit", "")).lower() in ("komplett nackt", "nackt"):
        naked_note = "completely nude, fully naked, no clothing, no underwear, "
    
    wardrobe = scene_data.get("outfit_free") or scene_data.get("outfit") or ""
    jewelry_list = scene_data.get("jewelry") or []
    jewelry = ", ".join(jewelry_list) if isinstance(jewelry_list, list) else str(jewelry_list)
    
    prompt = f"""[IDENTITY LOCK]
{chars}

[WARDROBE]
{wardrobe}
Jewelry: {jewelry}

[SCENE]
{naked_note}{action}
Location: {location_desc}
{last_frame_note}

[CAMERA]
{camera}

[LIGHTING]
{lighting}

[STYLE]
{style}

[NEGATIVE]
{negative}"""
    return prompt.strip()

def generate_filename(project_name: str, scene_name: str, typ: str, ext: str = "png") -> str:
    safe_proj = "".join(c if c.isalnum() else "_" for c in project_name)
    safe_scene = "".join(c if c.isalnum() else "_" for c in scene_name)
    return f"{safe_proj}_{safe_scene}_{typ}.{ext}"

def estimate_cost(duration: int = 5, resolution: str = "720p", is_video: bool = True, draft: bool = False, model: str = "wan26") -> float:
    if not is_video:
        return 0.01  # Flux Schnell
    # Ungefähre Kosten pro 5s basierend auf öffentlichen Angaben
    rates = {
        "wan26": 0.50,   # Wan 2.6 ~0.50$ / 5s
        "wan25": 0.50,   # Wan 2.5 ~0.50$ / 5s
        "wan22": 0.30,   # Wan 2.2 ~0.30$ / 5s
    }
    base = rates.get(model, 0.40)
    cost = base * (duration / 5)
    if draft:
        cost *= 0.5
    return round(cost, 2)

import json, os, requests

def load_endpoints():
    path = "endpoints.json"
    data = {}
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
    # Fallback auf Umgebungsvariablen
    env_map = {
        "image_generation": "IMAGE_ENDPOINT_ID",
        "video_generation": "VIDEO_ENDPOINT_ID",
        "nsfw_image_endpoint": "NSFW_IMAGE_ENDPOINT_ID",
        "nsfw_video_endpoint": "NSFW_VIDEO_ENDPOINT_ID",
        "cheap_image": "CHEAP_IMAGE_ENDPOINT_ID",
    }
    for key, env_var in env_map.items():
        if key not in data:
            data[key] = {}
        if not data[key].get("endpoint_id"):
            val = os.getenv(env_var, "")
            if val:
                data[key]["endpoint_id"] = val
                data[key]["provider"] = "runpod"
    return data

def call_generation_api(prompt: str, references: list = None, is_video: bool = False, explicit: bool = False, duration: int = 5, seed: int = None) -> dict:
    """Vereinfachte API-Anbindung nach dem Vorbild der Original-App."""
    import time
    endpoints = load_endpoints()
    key = "nsfw_image_endpoint" if explicit and not is_video else ("nsfw_video_endpoint" if explicit else ("video_generation" if is_video else "image_generation"))
    cfg = endpoints.get(key, {})
    endpoint_id = cfg.get("endpoint_id", "")
    # Key je nach Endpoint wählen
    if "ct5xe13ds26j9s" in endpoint_id or explicit:
        api_key = os.getenv("FLUX_API_KEY") or os.getenv("RUNPOD_API_KEY", "")
    else:
        api_key = os.getenv("RUNPOD_API_KEY") or os.getenv("FLUX_API_KEY", "")
    
    if not endpoint_id or not api_key:
        return {"ok": False, "error": "Kein Endpoint oder API-Key konfiguriert", "mode": "mock"}

    payload = {"input": {"prompt": prompt[:1500], "seed": seed if seed is not None else -1}}
    if is_video:
        payload["input"].update({"duration": duration or 5, "size": "720p"})
    else:
        payload["input"]["size"] = "1024x1024"

    url = f"https://api.runpod.ai/v2/{endpoint_id}/run"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=180)
        if r.status_code == 403:
            return {"ok": False, "error": "API-Fehler 403 – Key hat keine Berechtigung für diesen Endpoint"}
        if not r.ok:
            return {"ok": False, "error": f"API-Fehler {r.status_code}", "details": r.text[:300]}
        data = r.json()
        # Polling für async Jobs - immer wenn job_id vorhanden und kein output
        job_id = data.get("id")
        if job_id and not data.get("output"):
            status_url = f"https://api.runpod.ai/v2/{endpoint_id}/status/{job_id}"
            for _ in range(60):
                time.sleep(3)
                sr = requests.get(status_url, headers=headers, timeout=30)
                if sr.ok:
                    st = sr.json()
                    status = st.get("status", "")
                    if status == "COMPLETED":
                        data = st
                        break
                    if status in ("FAILED", "CANCELLED", "TIMED_OUT"):
                        error_detail = st.get("error") or st.get("output") or str(st)[:300]
                        return {"ok": False, "error": f"Job fehlgeschlagen: {status}", "detail": error_detail}
                    # IN_QUEUE oder IN_PROGRESS - weiter warten
        # Bild aus der Antwort extrahieren
        image_url = None
        out = data.get("output") or data.get("result") or {}
        if isinstance(out, dict):
            image_url = out.get("image_url") or out.get("url") or out.get("image")
            if not image_url and out.get("images"):
                imgs = out["images"]
                image_url = imgs[0] if isinstance(imgs, list) and imgs else None
        return {"ok": True, "response": data, "image_url": image_url, "mode": "live", "endpoint": endpoint_id}
    except Exception as e:
        return {"ok": False, "error": str(e)}
