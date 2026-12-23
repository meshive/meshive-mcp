# Vast.ai to Meshive: inventory, field map and differences

Read-only inventory commands for Vast.ai, how each Vast.ai setting maps to a Meshive tool argument, and what differs from the Runpod data copy.

## Inventory (read only)

Run only these `vastai` commands against Vast.ai:

```bash
vastai show instances
vastai show instance <ID> --raw
vastai show volumes
vastai show endpoints
vastai show workergroups
vastai ssh-url <ID>
vastai logs <ID> --tail 100
```

Record for each instance: image, launch mode, `args`, entrypoint and on-start script, variable names, port maps (`-p`), volumes (`-v V.<id>:/path`), disk size, GPU name and count, label, status. `--raw` output can include secret values: write down names only, and never repeat a value.

## Field map

| Vast.ai | Meshive |
| --- | --- |
| Image (`--image`) | `templates(image=...)` to read it, then an official template with that image or `save_template(name=..., image=...)`. The image needs a `linux/amd64` build. |
| `gpu_name`, `num_gpus`, `gpu_ram` | `gpu_model` as `gpus` names it, `gpu_count`, `gpu_vram_gb` |
| `--args` | `command`: the image's ENTRYPOINT (from `templates(image=...)`) followed by those arguments, since `command` replaces ENTRYPOINT and CMD. |
| `--entrypoint` | `command`, written as the whole command line. |
| `--onstart-cmd` under the SSH or Jupyter launch mode | If it only restarts the image's own server, no `command`: the image runs its own ENTRYPOINT and CMD. Otherwise make its steps part of `command`. |
| Launch mode (SSH, Jupyter, entrypoint) | None. The image starts the way it was built and SSH works beside it (`ssh_access` when the user asks). |
| Container disk (`--disk`) | None: Meshive sizes the system disk and it doesn't keep data. Data that lived on the container disk goes to a volume at the same path. What was installed there doesn't move. |
| Volume (`-v V.<id>:/path`) | `local_volumes=[{"name": ..., "mount_path": "/path", "size_gb": N}]`, at least 10 GiB and the data size × 1.1; or network storage (`create_storage`, then `volumes`) if other pods need it. |
| Variables (`-e KEY=VALUE`) | Plain ones in `env`. Leave secret ones out of the tool calls: the user adds them with their values in the console before the app starts, in the pod's variables only after the data is verified, as in [runpod.md](runpod.md). |
| Port maps (`-p 8000:8000`) | Template ports, served over HTTPS and locked by default. |
| Raw TCP and UDP ports | None; use an SSH tunnel. |
| Registry login (`--login`) | The user adds the login in the console; `source_credentials` gives its `registry_login_id` for `save_template`. |
| Interruptible instance (bid) | `rental_type="spot"`: one listed price, no bid, network storage only. |
| Offer search filters (reliability, location, CUDA version, network speed, verified) | Meshive places the pod. `gpus(min_uptime=..., region=..., min_cuda=..., min_download_mbps=..., min_upload_mbps=...)` shows which machines match, but only CUDA is enforced at placement: `min_cuda` on `create_pod`. Verified has no equivalent. `max_price_per_hour` caps the rate. |
| `CONTAINER_ID`, `VAST_CONTAINERLABEL` in the app | `HOSTNAME`. `PUBLIC_IPADDR`, `VAST_TCP_PORT_*` and `CONTAINER_API_KEY` have no equivalent. |
| Serverless endpoint and workergroup with the vLLM template | `detect_model`, `register_model`, `deploy_serving` as in [runpod.md](runpod.md). Calls through `openai.vast.ai` change base URL and key. |
| Custom PyWorker or Deployment | Guidance only: a task for a job that runs to the end, or a pod for a server that stays up. The user decides. |

## Moving data

Follow "Moving volume data" in [runpod.md](runpod.md), with these differences:

- **Where the data is.** On Vast.ai the container disk keeps its files until the instance is destroyed, so data can be there as well as on a volume. Find the folders that hold the user's data (often `/workspace`) with `df -h` and `du -sh`, and run the script once per folder, each with its own prefix. When the data is on the container disk, the temporary folder is on the same disk, and the free-space check counts that.
- **SSH.** `vastai ssh-url <ID>` prints `ssh://root@<host>:<port>`; use `ssh -T -p <port> root@<host>` in the SSH command. Proxy SSH works on every machine but is slower; direct SSH needs a machine with open ports. Interactive logins open tmux; a command sent this way doesn't need it. If the command fails, use a terminal in the instance (such as the Jupyter terminal) with the web terminal steps.
- **Links into the image and provisioned models.** Vast.ai images can link files under `/workspace` to the image, such as ComfyUI's SD 1.5 checkpoint to `/opt/model_store`: list links that point outside the data (`find /workspace -type l -lname '/*'`) and copy their targets with another run. Models that a provisioning script (`PROVISIONING_SCRIPT`) downloaded from a URL it names can be downloaded again ("Public models" in [runpod.md](runpod.md)). ComfyUI: [comfyui.md](comfyui.md).
- **Installed packages.** The image's Python environment (such as `/venv/main`) is on the container disk and doesn't move; packages added there for extensions are reinstalled on Meshive.
- **Stopped instance.** Its files can be read only while it runs, and Vast.ai bills it then. Show the cost and ask first; after the copy, ask whether to stop it again.
- **Volumes** belong to one machine, so read them from an instance that mounts them.
- **Data already in a bucket** (Cloud Sync): the user can connect that bucket in the Meshive console, and its files can be registered as assets without copying them and placed in a pod when it starts (`import_asset` says which links a pod can take). Ask the user whether that fits better than the script.
- **Ports.** A Vast.ai port was open to anyone with the IP and port. Tell the user that Meshive ports start locked, and that a program needs an access key.

Sources: [Migrate from Vast.ai](https://docs.meshive.ai/migrate/vast/), [Vast.ai SSH](https://docs.vast.ai/guides/instances/connect/ssh).
