"""Built-in, asset-free meme templates supported by the local renderer."""

MEME_TEMPLATES: tuple[dict[str, str], ...] = (
    {"id": "drake_hotline", "layout": "choice", "top_label": "NOT THIS", "bottom_label": "THIS", "accent": "#FF745E"},
    {"id": "distracted_boyfriend", "layout": "distraction", "top_label": "THE DISTRACTION", "bottom_label": "THE PRIORITY", "accent": "#FFBC42"},
    {"id": "midwit", "layout": "spectrum", "top_label": "THE SIMPLE TAKE", "bottom_label": "THE OVERTHINKING", "accent": "#6AA8FF"},
    {"id": "two_buttons", "layout": "buttons", "top_label": "OPTION A", "bottom_label": "OPTION B", "accent": "#FF6384"},
    {"id": "grus_plan", "layout": "plan", "top_label": "THE PLAN", "bottom_label": "THE PLOT TWIST", "accent": "#AB82FF"},
    {"id": "expanding_brain", "layout": "levels", "top_label": "LEVEL 1", "bottom_label": "GALAXY BRAIN", "accent": "#43D9BD"},
    {"id": "change_my_mind", "layout": "sign", "top_label": "HOT TAKE", "bottom_label": "CHANGE MY MIND", "accent": "#FF9F43"},
    {"id": "is_this_pigeon", "layout": "point", "top_label": "THE DEVELOPER", "bottom_label": "IS THIS A FEATURE?", "accent": "#77DD77"},
    {"id": "this_is_fine", "layout": "fire", "top_label": "PRODUCTION IS ON FIRE", "bottom_label": "THIS IS FINE", "accent": "#FF5C5C"},
    {"id": "bugs_bunny_no", "layout": "nope", "top_label": "NOPE", "bottom_label": "NOT SHIPPING THAT", "accent": "#F2D16B"},
    {"id": "success_kid", "layout": "success", "top_label": "IT WORKED LOCALLY", "bottom_label": "AND IN PRODUCTION", "accent": "#55D187"},
    {"id": "trade_offer", "layout": "trade", "top_label": "I OFFER YOU", "bottom_label": "A WORKING BUILD", "accent": "#68B7FF"},
    {"id": "uno_reverse", "layout": "reverse", "top_label": "THE BUG REPORT", "bottom_label": "THE BUG WAS MY CODE", "accent": "#FF6B6B"},
    {"id": "expectation_reality", "layout": "split", "top_label": "EXPECTATION", "bottom_label": "REALITY", "accent": "#BD93F9"},
    {"id": "rubber_duck_debugging", "layout": "duck", "top_label": "EXPLAIN IT TO THE DUCK", "bottom_label": "FOUND THE BUG", "accent": "#FFD166"},
    {"id": "stack_overflow", "layout": "terminal", "top_label": "SEARCHING FOR ANSWERS", "bottom_label": "COPY, PASTE, PRAY", "accent": "#F48024"},
    {"id": "deploy_friday", "layout": "calendar", "top_label": "DEPLOY ON FRIDAY", "bottom_label": "WHAT COULD GO WRONG?", "accent": "#FF6B6B"},
    {"id": "ai_hallucination", "layout": "warning", "top_label": "AI SAID IT'S TRUE", "bottom_label": "THE SOURCE: TRUST ME", "accent": "#FFC857"},
    {"id": "rubber_stamp_approved", "layout": "stamp", "top_label": "REVIEWED BY AI", "bottom_label": "APPROVED BY NOBODY", "accent": "#F06A9B"},
    {"id": "merge_conflict", "layout": "merge", "top_label": "MY BRANCH", "bottom_label": "MAIN BRANCH", "accent": "#A78BFA"},
)

MEME_TEMPLATE_IDS: tuple[str, ...] = tuple(item["id"] for item in MEME_TEMPLATES)
MEME_TEMPLATE_BY_ID: dict[str, dict[str, str]] = {item["id"]: item for item in MEME_TEMPLATES}
