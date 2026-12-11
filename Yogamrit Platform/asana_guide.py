import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from functools import lru_cache
GUIDE_PATH = Path(__file__).resolve().parent / "asana_instructions.json"

POSE_ALIASES = {
    "vrakshasana": "Vrikshasana",
    "vrikshasana": "Vrikshasana",
    "pachim uttansana": "Panchim Uttanasan",
    "panchim uttanasan": "Panchim Uttanasan",
    "paschimottanasana": "Panchim Uttanasan",
    "hasta uttanasana": "Hasta Uttanasan",
    "hasta uttanasan": "Hasta Uttanasan",
    "tadasana": "Taadasana",
    "taadasana": "Taadasana",
    "vajrasana": "Vajrasana",
    "padmasana": "Padmasana",
    "bhujangasana": "Bhujangasana",
}

@lru_cache(maxsize=1)
def load_asana_guide() -> Dict[str, Dict[str, Any]]:
    """Load the canonical 7-pose guide from asana_instructions.json."""
    with open(GUIDE_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {k: v for k, v in data.items() if k != "No Asana" and v}


def get_asana_info(pose_name: Optional[str]) -> Optional[Dict[str, Any]]:
    """Resolve a predicted pose name (or alias) to its guide entry."""
    if not pose_name or pose_name == "No Asana":
        return None
    guide = load_asana_guide()
    if pose_name in guide:
        return guide[pose_name]
    canonical = POSE_ALIASES.get(pose_name.strip().lower())
    if canonical and canonical in guide:
        return guide[canonical]
    return None


def list_asana_entries() -> List[Dict[str, Any]]:
    """Return all supported poses in consistent display order."""
    guide = load_asana_guide()
    return list(guide.values())
