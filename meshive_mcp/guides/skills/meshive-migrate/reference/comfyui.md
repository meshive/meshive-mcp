# ComfyUI to Meshive: template, folders, nodes and the check

How a ComfyUI pod or instance on Runpod or Vast.ai maps to Meshive's official ComfyUI template, which folders move, and how to prove it works.

## Template

Use the official template named `ComfyUI` (`templates(app_type="generative")`; the `ComfyUI - <model>` ones add a model set). Its image holds ComfyUI and its Python packages, and runs ComfyUI with the data folder `/workspace/ComfyUI`: `models`, `input`, `output`, `user/default/workflows`, `custom_nodes`. Port 3000 is the UI and the API. Its ports start locked; the UI login is `ACCESS_PASSWORD`, which the console shows on Connect.

Don't `save_template` the source image (such as `vastai/comfy` or a Runpod ComfyUI image): its start scripts expect that platform's portal, provisioning and tokens. Say in the plan that the ComfyUI version becomes the image's (`system_stats` gives both).

## What moves

| Source (under its ComfyUI folder) | Meshive |
| --- | --- |
| `models/<folder>/...` | Same path under `/workspace/ComfyUI`. |
| `input`, `output` | Same paths. |
| `user/default/workflows` (saved workflows) | Same path. |
| Rest of `user` (`comfyui.db`, settings, Manager cache, logs) | Leave it: it belongs to the source's ComfyUI version. Say so. |
| `custom_nodes/<node>` | Don't copy: the Python packages they need live in the source's own environment, its container disk or a virtualenv tied to its ComfyUI version (such as `.venv-cu128` in Runpod's image). List them with their repos (`git -C <node> remote get-url origin`) and compare with `ls /workspace/ComfyUI/custom_nodes` on the Meshive pod, which already has many. Name only the missing ones; the user installs those with its ComfyUI-Manager, which installs their packages. Leave out ComfyUI-Manager itself and platform-only nodes (such as `ComfyUI-RunpodDirect`), and say why. |
| App code (`main.py`, `comfy/`, ...) | Leave it: the image has its own. |
| A link into the image, such as Vast.ai's `models/checkpoints/v1-5-pruned-emaonly-fp16.safetensors -> /opt/model_store/...` | Copy the target: another script run on that folder, with its own prefix. |
| A public model with a URL in the provisioning script, or a Hugging Face repo | Download it again ("Public models" in [runpod.md](runpod.md)). |

To move only those, unpack into a staging folder on the volume, verify there, then copy:

1. Size the volume for the data twice over while staging (data × 2.2), or ask the user.
2. Unpack with `tar -C /workspace/mshv-<prefix> -xf -`, and run the Verify check of [runpod.md](runpod.md) with `cd /workspace/mshv-<prefix>`.
3. Copy without overwriting, then check the copies against the same manifest, whose paths start at the source folder:

```bash
S=/workspace/mshv-<prefix>/ComfyUI; mkdir -p /workspace/ComfyUI/user/default
cp -an "$S/models" "$S/input" "$S/output" /workspace/ComfyUI/
[ -d "$S/user/default/workflows" ] && cp -an "$S/user/default/workflows" /workspace/ComfyUI/user/default/
cd /workspace && grep -E '  \./ComfyUI/(models|input|output|user/default/workflows)/' /inputs/<prefix>-manifest/mshv-manifest.sha256 |
  sha256sum -c --quiet - && echo copied
```

The paths assume the source folder was `/workspace` with ComfyUI in `/workspace/ComfyUI`; adjust them to what the inventory showed. After the restore and a working check, ask before deleting the staging folder.

## Check that it works

A page answering 200 is not enough. Send one generation through the API inside the pod with `run_command`: an API-format workflow for a checkpoint the user moved (`CheckpointLoaderSimple`, two `CLIPTextEncode`, `EmptyLatentImage`, `KSampler`, `VAEDecode`, then `PreviewImage`, so nothing lands in a watched output folder), posted as `{"prompt": <workflow>}` to `http://localhost:3000/prompt`, then poll `http://localhost:3000/history/<prompt_id>` until its status is `success`. Another GPU gives a different image for the same seed: compare the status, not the pixels.
