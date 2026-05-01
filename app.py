from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any

import streamlit as st
from anthropic import Anthropic


APP_TITLE = "AllergyGuard"
CLAUDE_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-3-7-sonnet-20250219")
TOP_9_ALLERGENS = [
    "Milk",
    "Egg",
    "Fish",
    "Crustacean Shellfish",
    "Tree Nuts",
    "Peanuts",
    "Wheat",
    "Soybeans",
    "Sesame",
]
PROFILE_OPTIONS = ["Severe Nut Allergy", "Celiac/Gluten Free", "Custom"]
PROFILE_ICONS = {
    "Severe Nut Allergy": Path("assets/severe_nut.png"),
    "Celiac/Gluten Free": Path("assets/celiac_gluten_free.png"),
    "Custom": Path("assets/custom.png"),
}
PROFILE_DEFAULTS = {
    "Severe Nut Allergy": {
        "allergens": ["Peanuts", "Tree Nuts"],
        "notes": "Avoid peanuts, tree nuts, and any food with likely nut contamination.",
    },
    "Celiac/Gluten Free": {
        "allergens": ["Wheat", "Gluten", "Barley", "Rye", "Malt"],
        "notes": "Avoid gluten-containing ingredients and cross-contact with gluten.",
    },
    "Custom": {
        "allergens": [],
        "notes": "Use the selected checkboxes below.",
    },
}
INPUT_PROMPT = (
    "Extract the text from this menu accurately.\n"
    "Cross-reference this text against the user's [ALLERGY] profile.\n"
    "Output a JSON object for each dish with: Name, Risk Level, and Reasoning."
)


st.set_page_config(page_title=APP_TITLE, page_icon="🥗", layout="wide")


@st.cache_resource
def get_anthropic_client() -> Anthropic:
    api_key = st.secrets.get("ANTHROPIC_API_KEY", os.getenv("ANTHROPIC_API_KEY"))
    if not api_key:
        return Anthropic()
    return Anthropic(api_key=api_key)


def ensure_session_state() -> None:
    defaults: dict[str, Any] = {
        "selected_profile": "Severe Nut Allergy",
        "selected_allergens": PROFILE_DEFAULTS["Severe Nut Allergy"]["allergens"],
        "profile_notes": PROFILE_DEFAULTS["Severe Nut Allergy"]["notes"],
        "profile_icon": str(PROFILE_ICONS["Severe Nut Allergy"]),
        "last_result": None,
        "menu_text": "",
        "menu_photo": None,
        "input_mode": "Paste Restaurant Menu/Dish",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def profile_icon_widget(profile_name: str) -> None:
    icon_path = PROFILE_ICONS.get(profile_name)
    if icon_path and icon_path.exists():
        st.sidebar.image(str(icon_path), width=52)
    else:
        labels = {
            "Severe Nut Allergy": "🥜",
            "Celiac/Gluten Free": "🌾",
            "Custom": "⚙️",
        }
        st.sidebar.markdown(
            f"<div style='font-size:32px; line-height:1; padding:4px 0;'>{labels.get(profile_name, '🧾')}</div>",
            unsafe_allow_html=True,
        )


def sync_profile_state(profile_name: str) -> None:
    if profile_name == "Custom":
        selected = [
            allergen
            for allergen in TOP_9_ALLERGENS
            if st.session_state.get(f"allergen_{slugify(allergen)}", False)
        ]
        st.session_state.selected_allergens = selected
        st.session_state.profile_notes = "Use the selected top 9 allergen checkboxes."
    else:
        st.session_state.selected_allergens = PROFILE_DEFAULTS[profile_name]["allergens"]
        st.session_state.profile_notes = PROFILE_DEFAULTS[profile_name]["notes"]

    st.session_state.selected_profile = profile_name
    st.session_state.profile_icon = str(PROFILE_ICONS.get(profile_name, ""))


def build_profile_payload() -> dict[str, Any]:
    return {
        "name": st.session_state.selected_profile,
        "allergens": st.session_state.selected_allergens,
        "notes": st.session_state.profile_notes,
    }


def extract_json(text: str) -> Any:
    cleaned = text.strip()
    if not cleaned:
        return []

    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"(\{.*\}|\[.*\])", cleaned, flags=re.DOTALL)
        if match:
            return json.loads(match.group(1))
        raise


def call_claude_for_text(menu_text: str, profile: dict[str, Any]) -> str:
    client = get_anthropic_client()
    message = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1500,
        temperature=0,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            f"{INPUT_PROMPT}\n\n"
                            f"Allergy profile: {json.dumps(profile, ensure_ascii=False)}\n\n"
                            f"Menu text:\n{menu_text}"
                        ),
                    }
                ],
            }
        ],
    )
    return "".join(block.text for block in message.content if getattr(block, "type", None) == "text")


def call_claude_for_image(image_file: Any, profile: dict[str, Any]) -> str:
    client = get_anthropic_client()
    image_bytes = image_file.getvalue()
    image_source = {
        "type": "base64",
        "media_type": image_file.type or "image/png",
        "data": base64.b64encode(image_bytes).decode("utf-8"),
    }
    message = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1500,
        temperature=0,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": image_source,
                    },
                    {
                        "type": "text",
                        "text": (
                            f"{INPUT_PROMPT}\n\n"
                            f"Allergy profile: {json.dumps(profile, ensure_ascii=False)}"
                        ),
                    },
                ],
            }
        ],
    )
    return "".join(block.text for block in message.content if getattr(block, "type", None) == "text")


ensure_session_state()

st.sidebar.title("Profile")
selected_profile = st.sidebar.radio(
    "Choose a mock profile",
    PROFILE_OPTIONS,
    index=PROFILE_OPTIONS.index(st.session_state.selected_profile),
    key="profile_selector",
)

# The radio callback stores the last chosen profile, but we keep state in sync here too.
sync_profile_state(selected_profile)
profile_icon_widget(selected_profile)
st.sidebar.caption(st.session_state.profile_notes)
st.sidebar.markdown("**Selected allergens**")
st.sidebar.write(
    ", ".join(st.session_state.selected_allergens) if st.session_state.selected_allergens else "None selected"
)

if selected_profile == "Custom":
    st.sidebar.markdown("### Top 9 allergens")
    for allergen in TOP_9_ALLERGENS:
        key = f"allergen_{slugify(allergen)}"
        if key not in st.session_state:
            st.session_state[key] = False
        st.sidebar.checkbox(allergen, key=key, on_change=sync_profile_state, args=("Custom",))
    sync_profile_state("Custom")

st.title("Restaurant Menu Risk Check")
st.write(
    "Paste a menu, or use the camera to capture one, and send it to Claude 3.7 Sonnet for allergy-aware risk analysis."
)

input_mode = st.radio(
    "Input method",
    ["Paste Restaurant Menu/Dish", "Capture Menu Photo"],
    horizontal=True,
    key="input_mode",
)

menu_text = ""
menu_photo = None

if input_mode == "Paste Restaurant Menu/Dish":
    menu_text = st.text_area(
        "Paste Restaurant Menu/Dish",
        key="menu_text",
        height=260,
        placeholder="Paste the restaurant menu, dish description, or ingredient list here.",
    )
else:
    menu_photo = st.camera_input(
        "Capture Menu Photo",
        key="menu_photo",
        help="Take a clear photo of the menu so Claude can read it directly.",
    )

check_clicked = st.button("Check Risk", type="primary")

if check_clicked:
    profile_payload = build_profile_payload()
    if input_mode == "Paste Restaurant Menu/Dish" and not menu_text.strip():
        st.error("Please paste a menu or dish description before checking risk.")
    elif input_mode == "Capture Menu Photo" and menu_photo is None:
        st.error("Please capture a menu photo before checking risk.")
    else:
        with st.spinner("Checking risk with Claude 3.7 Sonnet..."):
            try:
                if input_mode == "Paste Restaurant Menu/Dish":
                    raw_response = call_claude_for_text(menu_text, profile_payload)
                else:
                    raw_response = call_claude_for_image(menu_photo, profile_payload)

                st.session_state.last_result = raw_response
                parsed = extract_json(raw_response)

                st.success("Risk check complete.")
                st.subheader("Claude Output")
                st.json(parsed)

                if isinstance(parsed, list):
                    st.subheader("Quick View")
                        st.dataframe(parsed, width="stretch")
                elif isinstance(parsed, dict):
                    st.subheader("Quick View")
                        st.dataframe([parsed], width="stretch")
                else:
                    st.write(parsed)
            except Exception as exc:
                st.error(f"Claude request failed: {exc}")
                if st.session_state.last_result:
                    st.subheader("Last raw response")
                    st.code(st.session_state.last_result)

if st.session_state.last_result and not check_clicked:
    with st.expander("Last analysis", expanded=False):
        st.code(st.session_state.last_result)
