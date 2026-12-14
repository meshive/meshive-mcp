# Runpod to Meshive: inventory, field map and data copy

Read-only inventory commands for Runpod, how each Runpod setting maps to a Meshive tool argument, and the commands that copy a volume to Meshive and prove it arrived.

## Inventory (read only)

Use a Runpod MCP server's list and get tools if one is connected, or these `runpodctl` commands. Run nothing else against Runpod.

```bash
runpodctl pod list --all
runpodctl pod get <pod-id> --include-network-volume
runpodctl pod logs <pod-id> --tail 100
runpodctl ssh info <pod-id>
runpodctl template get <template-id>
runpodctl network-volume list
runpodctl network-volume get <volume-id>
runpodctl serverless list --include-template
runpodctl serverless get <endpoint-id> --include-template
```

Record for each pod: image, GPU type and count, container start command, variable names, ports (`/http` or `/tcp`), volume size and mount path (usually `/workspace`), network volume and its data center, registry credential name, status. `pod get`, `--include-template` and `runpodctl serverless env` can print secret values: write down names only, and never repeat a value. `{{ RUNPOD_SECRET_<name> }}` in a variable is a secret too.

With a shell in the pod (see [Run the script](#run-the-script)), also read how big the data is and how much room is outside it:

```bash
du -sh /workspace
df -h /tmp
```

## Field map

| Runpod | Meshive |
| --- | --- |
| Image (`imageName`) | `templates(image=...)` to read it, then an official template with that image or `save_template(name=..., image=...)`. The image needs a `linux/amd64` build. |
| GPU type (`NVIDIA GeForce RTX 5090`), count | `gpu_model="RTX 5090"` as `gpus` names it, `gpu_count` |
| Container start command (`dockerStartCmd`) | The template's `command`, or the one set at the restore. Runpod passes it to the image's ENTRYPOINT as arguments; Meshive's `command` replaces ENTRYPOINT and CMD, so write ENTRYPOINT (from `templates(image=...)`) followed by those arguments. No start command on Runpod: none on Meshive either. |
| Volume disk (`volumeInGb`, `volumeMountPath`) | `local_volumes=[{"name": "workspace", "mount_path": "/workspace", "size_gb": N}]`, at least 10 GiB and at least the data size × 1.1. Not on spot pods. |
| Network volume | `create_storage(name=..., size_gb=N)`, then `volumes=[{"storage": "<pv_name>", "mount_path": "/workspace"}]`. Any pod in the workspace can mount it. |
| Container disk (`containerDiskInGb`) | None: Meshive sizes the system disk. What was installed there doesn't move. |
| Variables (`env`) | Plain ones in `env`. Leave secret ones out of `save_template` and `create_pod`; the user adds them with their values in the console before the app starts, in the template's variables before the pod is created or in the pod's only after the data is verified (a console edit restarts the pod, which would cut the unpack short). |
| HTTP ports (`8000/http`) | Template ports, served over HTTPS and locked by default. |
| TCP ports (`22/tcp` and others) | None. SSH works without a port (`ssh_access` when the user asks); other protocols go through an SSH tunnel. |
| Registry credential | The user adds the login in the console; `source_credentials` gives its `registry_login_id` for `save_template`. |
| Spot (`interruptible`) | `rental_type="spot"`, network storage only. |
| Secure or Community Cloud, data center, country | None: Meshive places the pod. Optional premiums narrow the machines. |
| `RUNPOD_*` variables in the app | `RUNPOD_POD_ID` becomes `HOSTNAME`; the others have no equivalent. |
| Serverless endpoint with the vLLM worker | `detect_model(huggingface_repo=...)`, `register_model(...)`, `deploy_serving(model_registration_id=..., price_cap_per_hour=..., min_replicas=1, max_replicas=N)`. Calls change base URL and key; `/run` and `/runsync` have no equivalent. |
| Serverless endpoint with a custom handler | Guidance only: a task for a job that runs to the end, or a pod for a server that stays up. The user decides. |

## Moving volume data

1. Pack and upload on the source pod (the script), leaving out the public models to download again ("Public models").
2. Create the receiving pod with the parts as input assets.
3. Unpack.
4. Verify.
5. Restore the start command.
6. Clean up.

### What the script does

`scripts/pack_workspace.sh <source-dir> <meshive-workspace> <asset-name-prefix> [part-size, default 20G [skip-path ...]]` runs where the data is and only reads `<source-dir>`:

1. **Free space.** It stops with exit status 3 unless the temporary folder (under `$TMPDIR`, default `/tmp`, outside the source) has the part size plus 1 GiB free: 21 GiB at the default, or less when all the data is smaller than one part.
2. **Temporary CLI.** It installs the `meshive` CLI into a Python venv in that folder, or with `pip install --target` when the image has no venv. Nothing is installed into the system.
3. **Manifest.** `mshv-manifest.sha256` holds the SHA-256 of every file; `mshv-tree.txt` lists every folder and symbolic link with its target. Each skip path (a file or folder relative to `<source-dir>`) stays out of the parts and of these two lists; the checksums of its files go to `mshv-skipped.sha256`.
4. **Key.** It reads `MESHIVE_API_KEY` from the environment, or asks on the terminal without echo. It never takes the key as an argument or writes it to a file.
5. **Parts.** `tar` streams the folder into `split --filter`, so only one part is on disk at a time. Each part is uploaded as asset `<prefix>-part-000`, `-001` and so on, then deleted; the manifest becomes asset `<prefix>-manifest`. While a part uploads, the `meshive` CLI writes `Uploaded 2.10 of 6.80 GiB (30%), 7.8 MiB/s` to stderr every 30 seconds (meshive 1.13 and later).

It prints the asset ids on stdout, one per line, the parts in order and the manifest last, and removes its temporary folder when it ends or fails. It needs bash, GNU coreutils and findutils, tar and Python 3.10 or newer. Pick a prefix no other asset uses, such as `rp-<pod-id>`: a name that is taken gets a `-2` suffix.

### The key

Ask the user to create an API key in the console (**Credentials › SDK & CLI keys**), **Read & write**, expiring after 1 day. It must reach the source only through an environment variable: never in chat, in a file, or as a command argument.

With a shell, the key has to be in the environment your commands run in. Check it with `[ -n "$MESHIVE_MIGRATE_KEY" ] && echo set`, never by printing it. If it isn't set, give the user one way: end this session, run `read -rs MESHIVE_MIGRATE_KEY && export MESHIVE_MIGRATE_KEY` in their own terminal (it waits, silently, for the key and Enter; show it on one line in a code block, since a line break in the copy breaks it), and start you again from that terminal in this conversation (Claude Code: `claude --continue`). Don't suggest a `!` command for it: that shell ends with the command, so the variable is gone, and the line lands in the transcript. Don't hand the user an SSH command to run the script either: in the foreground a dropped connection stops the upload.

### Run the script

First ask the user to pause or stop whatever in their pod writes to `/workspace` (a training run, a notebook kernel, the app). The user does that; you don't stop the pod. If the writer is the container's main process (such as the app the pod's start command runs), stopping it may restart the container: ask the user to pause the work inside the app instead, or to accept a restart and run the packing afterwards. A file that changes while it is packed stops the run (see "If it stops").

**Over SSH**, when `runpodctl ssh info` shows full SSH: a public IP with port 22 exposed. Runpod's proxied basic SSH has fewer features; if the command fails over it, use the web terminal. With the key in your environment ("The key"), send the key line first and the script after it. The script is saved on the source and runs there on its own, so a dropped SSH connection doesn't stop the upload; the key stays in that run's environment only:

```bash
{ printf '%s\n' "$MESHIVE_MIGRATE_KEY"; cat <skill folder>/scripts/pack_workspace.sh; } |
  ssh -T -p <port> -i <key-path> <user>@<host> 'read -r MESHIVE_API_KEY && export MESHIVE_API_KEY && cat > /tmp/mshv-pack.sh || exit 1; nohup setsid sh -c "bash /tmp/mshv-pack.sh /workspace <workspace> <prefix> 20G <skip-path> ... > /tmp/mshv-<prefix>.out 2> /tmp/mshv-<prefix>.err; echo \$? > /tmp/mshv-<prefix>.status" < /dev/null > /dev/null 2>&1 & echo started'
```

Copy it as written: the `|| exit 1;` before `nohup` keeps only the run in the background. Leave out `20G <skip-path> ...` when nothing is skipped; a skip path with spaces goes in single quotes. If it doesn't print `started`, or `setsid` is missing, nothing ran: tell the user. The run lasts as long as the uploads. Never wait for the end in one go, such as a loop or a background job that runs until the status file appears. End every wait within 3 minutes (in Claude Code, a background `sleep 180`; a long foreground `sleep` is refused), then run this and tell the user the last `Uploaded … (N%), … /s` line and the time left it implies before waiting again; before the first such line, how long it has run and which part is going:

```bash
ssh -T -p <port> -i <key-path> <user>@<host> 'cat /tmp/mshv-<prefix>.status 2>/dev/null || echo running; tail -n 3 /tmp/mshv-<prefix>.err'
```

When the status file holds a number, the run has ended with that exit status: read the ids with `cat /tmp/mshv-<prefix>.out`, the progress and errors in the `.err` file, then remove `/tmp/mshv-pack.sh` and the three `/tmp/mshv-<prefix>.*` files at once, without asking: only this run made them. Before running it again, check that no run is still going (no status file yet, or `ls -d /tmp/mshv.*` on the source; a run that ended removes its own folder), then look in `assets` for `<prefix>-part-*` and `<prefix>-manifest`. The script can't resume, so with the user's yes delete those with `delete_asset` before a new run with a new prefix, rather than leaving duplicates that are billed.

### Without a shell

Do the inventory, mapping and plan with the Meshive tools. The first reply to a data-move request must contain, in the reply text itself (never a local file), the web terminal block below with the script from `guides(guide_id="meshive-migrate/scripts/pack_workspace.sh")`, ending with the `MSHV_EOF` line, then the run line with `/workspace`, the workspace and a prefix. Mark it "run only after you agree to the plan's costs (uploaded parts bill per GiB-month until deleted) and pause what writes to /workspace". Pod details and the plan come in that reply or after it, never before the block. The user runs it and pastes back the printed asset ids; continue from those. Never ask for the API key in chat.

**In the web terminal** (Runpod's **Connect** tab), or when you have no shell, the user pastes two things. First this block, with the whole script in place of the placeholder line; it only writes the script to a file:

```bash
cat > /tmp/mshv-pack.sh <<'MSHV_EOF'
<contents of scripts/pack_workspace.sh>
MSHV_EOF
```

Then this line on its own. The script asks for the key without echo; the user pastes it there, never in the chat, and sends you the ids the script prints at the end. A syntax error means the pasted file was damaged and nothing ran: paste the first block again.

```bash
bash /tmp/mshv-pack.sh /workspace <workspace> <prefix>
```

With public models to skip, add `20G` and the skip paths to that line.

**If it stops:** exit status 3 means too little free space. The message names the largest part size that fits (free space minus 1 GiB, in whole GiB), for example `rerun with part size 12G`, or says that even 1G doesn't fit. Show that to the user and ask before running again with it: smaller parts mean more assets to attach. The other way is `TMPDIR` set to a folder on another disk outside the data. Never delete or move the user's files to make room. Exit status 2 is a wrong argument or a missing key; 1 is anything else, with the error above it. Assets it uploaded before failing are listed on stderr; `assets` shows them by name. A new run starts over with a new prefix.

Exit status 1 after `tar: <file>: file changed as we read it` and `Packing or uploading stopped` means something wrote to `/workspace` during the run. `tar` still read to the end, so every part was uploaded (and is billed) but the manifest was not. Ask the user to pause or stop what writes there, then follow the rerun steps above: with a yes, delete that run's parts with `delete_asset`, and run again with a new prefix.

### Receiving pod

Call `estimate_pod`, then `create_pod(..., confirm=false)`, with the template, the GPU, `command="sleep infinity"`, storage at the source path (`local_volumes` or `volumes` as in the field map), `input_assets=["<part id>", ..., "<manifest id>"]` and `max_price_per_hour`. Put in the plan the hourly price with the new storage, the input volume the assets add (billed by size while they are attached), and the Asset Hub storage of the parts until they are deleted. Create with `confirm=true` and the preview's `operation_id` only after a yes. Wait in `pods` for `running`; placing the assets makes creation slower.

Input assets go to the default place `/inputs/<asset name>`, or to the template's path for that role. Look before unpacking, and use the paths you see:

```bash
find /inputs -maxdepth 2 | sort
```

### Unpack

`run_command(pod=..., background=true, command=...)` with:

```bash
cat /inputs/<prefix>-part-*/part-* | tar -C /workspace -xf -
```

Wait for it yourself, as for the upload: at most 3 minutes per wait (in Claude Code, a background `sleep 180`), then `command_status(pod=..., run_id=...)` and a line to the user on where it stands, until `state` is `exited`; `exit_code` must be 0. Never end your turn asking the user to say "continue": the same goes for the check and the downloads below.

### Verify

Run in the background the same way:

```bash
cd /workspace && m=/inputs/<prefix>-manifest && sha256sum -c --quiet "$m/mshv-manifest.sha256" &&
{ find . \( -type d -printf 'd %p\n' \) -o \( -type l -printf 'l %p -> %l\n' \) | LC_ALL=C sort |
  diff "$m/mshv-tree.txt" -; echo "diff-status $?"; } |
awk '/^> / { print "extra on Meshive:", substr($0, 3); next }
  /^diff-status [01]$/ { ok = 1; next }
  /^[0-9]/ || /^---$/ { next }
  { bad = 1; print }
  END { exit bad || !ok }' && echo verified
```

It passed only when `exit_code` is 0 and the output ends with `verified`. Report how many files, folders and links were checked (line counts of the two manifest files). An `extra on Meshive:` line is a folder or link the source didn't have (such as `lost+found`): it doesn't fail the check; report it. Anything else fails it: a `FAILED` line is a file that is missing or different, a `<` line a folder or link that is missing or different, and any other line means the check couldn't run. Then the data has not moved: say so and don't continue to the restore.

The check needs GNU `find` (`-printf`), `sha256sum` and `diff` in the receiving image. On a Busybox or Alpine image, install `coreutils`, `findutils` and `diffutils` first, or tell the user the check can't run in that image.

When the run skipped public models, download them now ("Public models") and check them too; the data has moved only when this passes as well:

```bash
cd /workspace && sha256sum -c --quiet /inputs/<prefix>-manifest/mshv-skipped.sha256 && echo verified
```

### Restore the start command

Read each part's and the manifest's `connection_id` with `pods(pod=..., include_assets=true)`. Then `update_pod(pod=..., command=..., remove_input_assets=[...], confirm=false)`: `command=""` returns to the template's command (the image's own ENTRYPOINT and CMD when the template sets none); otherwise pass the whole original command. After a yes, call it with `confirm=true` and the `operation_id`. The pod restarts and keeps its volume. Then `pods` until `running`, `logs`, and one real job the app does, such as an inference request or a generation sent with `curl` inside the pod against `http://localhost:<port>` with `run_command`. A page that answers 200 is not enough.

### Clean up

- On the source pod the script has removed its folder; `ls -d /tmp/mshv*` should list nothing. After the web terminal steps, the user runs `rm -f /tmp/mshv-pack.sh`. Remove only files this migration created.
- The user deletes the key in the console or lets it expire after a day.
- After the restore and the user's yes: `delete_asset(asset=...)` for each part and the manifest, each previewed with `confirm=false`. It fails while a pod still uses the asset.
- Runpod resources stay as they are.

## Public models

Download a model again on Meshive, instead of uploading it, only when its exact source is known and it is public:

- A Hugging Face cache folder `models--<org>--<name>` whose `snapshots/<commit>` the app uses: the repo `<org>/<name>` at that commit. Skip the files its snapshot links resolve to, not a folder: huggingface_hub 2.x keeps them in a `blobs` folder at the top of the cache, and `models--<org>--<name>/blobs` holds only links to them; older versions keep them in `models--<org>--<name>/blobs`. The links and refs travel in the parts.
- A file whose URL the source records, such as the model list of a Vast.ai provisioning script.

Private, gated or unknown files are copied. List both groups with their sizes in the plan; the user may choose a full copy.

1. Pass them to the script as skip paths relative to the source folder, for example `20G hf/blobs/3a/3a9f… hf/blobs/c1/c1e0… ComfyUI/models/checkpoints/model.safetensors`. For a Hugging Face model, list its files on the source, from the source folder:

   ```bash
   cd /workspace && find hf/models--Qwen--Qwen2.5-1.5B-Instruct/snapshots -type l -exec readlink -f {} \; | sed "s|^$(pwd -P)/||" | sort -u
   ```

   A printed path that still starts with `/` lies outside the source folder, so there is nothing to skip for it.
2. After the unpack, download them in the receiving pod to the same paths, in the background with `run_command`: `hf download <org>/<name> --revision <commit> --cache-dir <cache folder>` (`huggingface-cli download` on older images), or `curl -fL -o <path> '<url>'`.
3. Check them against `mshv-skipped.sha256` (Verify). A file that fails, a download that needs a token, or an image without these tools: copy those files instead, with another run of the script on that folder and a new prefix.

## Data that isn't on a running pod

- **Stopped pod.** Its volume can be read only while it runs, and Runpod bills it then. Show the hourly cost and ask. With a yes, the user starts it in the Runpod console, or you run `runpodctl pod start <pod-id>`. After the copy, ask whether to stop it again.
- **Network volume no pod mounts.** First choice: Runpod's S3-compatible API, if the volume's data center supports it. The user sets up the AWS CLI with their Runpod S3 API key in their own shell. On a Linux machine or container with room for the data, read it, never the other way round, and run the script there with that folder as `<source-dir>`:

  ```bash
  aws s3 sync --region <DATA-CENTER> --endpoint-url <endpoint> s3://<volume-id>/ ./volume-copy/
  ```

  `<endpoint>` is the data center's address from Runpod's S3 API page, `s3api-<data-center>.runpod.io` in lower case with `https://` in front.

  S3 objects can't hold symbolic links, empty folders or file modes, so those may not come across; tell the user before choosing this. Otherwise, a temporary Runpod pod that mounts the volume in its data center: show its hourly cost, create it only after a yes (or the user creates it), and delete it after the copy, again after a yes. The volume itself stays.

Sources: [Migrate from Runpod](https://docs.meshive.ai/migrate/runpod/), [Runpod CLI](https://docs.runpod.io/runpodctl/overview), [Runpod S3-compatible API](https://docs.runpod.io/storage/s3-api).
