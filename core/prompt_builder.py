
import json
from pathlib import Path

base_dir = Path(__file__).resolve().parent.parent

memory = json.loads((base_dir / "memory" / "project_history.json").read_text(encoding="utf-8"))
workflow = json.loads((base_dir / "config" / "workflow.json").read_text(encoding="utf-8"))
models = json.loads((base_dir / "config" / "models.json").read_text(encoding="utf-8"))

rules_text = "\n".join("- " + item["id"] + ": " + item["rule"] for item in memory["confirmed_rules"])
principles_text = "\n".join("- " + item for item in memory["important_principles"])
stages_text = "\n".join(str(stage["id"]) + ". " + stage["name"] + ": " + stage["rule"] for stage in workflow["stages"])
models_text = "\n".join(name + " (" + info["role"] + "): " + ", ".join(info["responsibilities"]) for name, info in models["models"].items())
shared_rules_text = "\n".join("- " + item for item in models["shared_rules"])

context = "PROJECT: " + memory["project"]
context += "\n\nCONFIRMED RULES:\n" + rules_text
context += "\n\nIMPORTANT PRINCIPLES:\n" + principles_text
context += "\n\nCOLLABORATION WORKFLOW:\n" + stages_text
context += "\n\nAI MODEL ROLES:\n" + models_text
context += "\n\nSHARED RULES:\n" + shared_rules_text
context += "\n\nFINAL APPROVAL: " + workflow["final_approval"]

print(context)
