"""图像模型禁止自绘气泡和文字的固定约束。"""

IMAGE_PROMPT_HARD_CONSTRAINT = (
    "No speech bubbles. No dialogue boxes. No text, no lettering, no captions, no sound effects. "
    "Leave the upper area of the panel clean and empty for later text overlay."
)

PANEL_COMPOSITION_GUIDANCE = (
    "Keep the main subject in the middle or lower area of the panel; do not fill the upper area."
)
