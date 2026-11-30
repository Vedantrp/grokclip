from pathlib import Path
import json
import cloud_ceo

img = Path("shreeman_frame1.png")
p = (
    "Look at this frame from Shreeman Legend stream. Is there a facecam? "
    "If yes, what are the exact pixel coordinates [x, y, w, h] in 1280x720? "
    "And what is on screen? "
    "Return JSON: {\"has_facecam\": bool, \"facecam\": [x,y,w,h], \"description\": \"...\"}"
)
res = cloud_ceo.call_ai_json(p, media_files=[("image/png", img)])
print(json.dumps(res, indent=2))
