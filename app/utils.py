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

def call_generation_api(prompt: str, references: list, is_video: bool = False, explicit: bool = False, duration: int = 5, seed: int = None) -> dict:
    """
    Robuster API-Call mit klarer Payload-Struktur und Fehlerbehandlung.
    references: Liste von dicts {'path', 'type', 'name', 'priority'}
    """
    endpoints = load_endpoints()
    if is_video:
        key = "nsfw_video_endpoint" if explicit else "video_generation"
    else:
        key = "nsfw_image_endpoint" if explicit else "image_generation"

    cfg = endpoints.get(key, {})
    endpoint_id = cfg.get("endpoint_id", "")
    # Modellspezifischen Key wählen
    if "flux" in endpoint_id.lower():
        api_key = os.getenv("FLUX_API_KEY") or os.getenv("RUNPOD_API_KEY", "")
    elif "wan-2-6" in endpoint_id or "wan26" in endpoint_id:
        api_key = os.getenv("WAN26_API_KEY") or os.getenv("RUNPOD_API_KEY", "")
    elif "wan-2-5" in endpoint_id or "wan25" in endpoint_id:
        api_key = os.getenv("WAN25_API_KEY") or os.getenv("RUNPOD_API_KEY", "")
    elif "wan-2-2" in endpoint_id or "wan22" in endpoint_id:
        api_key = os.getenv("WAN22_API_KEY") or os.getenv("RUNPOD_API_KEY", "")
    else:
        api_key = os.getenv("RUNPOD_API_KEY", "")

    # Payload im Format der RunPod Endpoints (Flux / Wan)
    ref_paths = [r.get("path") for r in references if r.get("path")]
    if is_video:
        # Format angepasst an die funktionierenden Curl-Beispiele
        payload = {
            "input": {
                "prompt": prompt[:1500],
                "image": ref_paths[0] if ref_paths else "",
                "negative_prompt": "deformed, bad anatomy, blurry, watermark",
                "size": "720p",
                "duration": duration or 5,
                "seed": seed if seed is not None else -1,
                "enable_prompt_expansion": False,
                "enable_safety_checker": not explicit
            }
        }
    else:
        payload = {
            "input": {
                "prompt": prompt[:1500],
                "seed": seed if seed else -1,
                "num_inference_steps": 4,
                "guidance": 7,
                "negative_prompt": "deformed, bad anatomy, inconsistent face, blurry, watermark",
                "image_format": "png",
                "width": 1024,
                "height": 1024,
                "enable_safety_checker": False
            }
        }
        if ref_paths:
            payload["input"]["reference_images"] = ref_paths[:3]

    result = {
        "mode": "mock" if not (endpoint_id and api_key) else "live",
        "endpoint": key,
        "references_sent": len(ref_paths[:5]),
        "payload_preview": {k: v for k, v in payload["input"].items() if k != "prompt"}
    }

    if not endpoint_id or not api_key:
        result["ok"] = True
        result["message"] = "Mock-Modus: Kein API-Key oder Endpoint konfiguriert"
        return result

    url = f"https://api.runpod.ai/v2/{endpoint_id}/runsync"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    try:
        r = requests.post(url, json=payload, headers=headers, timeout=180)
        result["status_code"] = r.status_code
        if r.ok:
            result["ok"] = True
            result["response"] = r.json()
        else:
            result["ok"] = False
            result["error"] = f"API-Fehler {r.status_code}"
            try:
                result["details"] = r.json()
            except:
                result["details"] = r.text[:500]
    except requests.exceptions.Timeout:
        result["ok"] = False
        result["error"] = "Timeout – der Endpoint hat zu lange gebraucht"
    except requests.exceptions.RequestException as e:
        result["ok"] = False
        result["error"] = f"Verbindungsfehler: {str(e)}"
    except Exception as e:
        result["ok"] = False
        result["error"] = f"Unerwarteter Fehler: {str(e)}"

    return result
