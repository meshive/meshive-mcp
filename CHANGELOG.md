# Changelog

All notable changes to the Meshive MCP server. The hosted server at `https://mcp.meshive.ai/mcp` always runs the
latest release; self-hosted images are published to Docker Hub as `meshive/meshive-mcp:<version>`.

## Unreleased

### Added

- **`submit_task` and `estimate_task` run code from GitHub**: `project` takes `repo`, a link to a repo, branch or commit,
  instead of `asset`. A private repo is read with a token saved as a workspace secret, passed as
  `env: {"GITHUB_TOKEN": "{{secret:NAME}}"}`. `tasks` shows the `repo`, `ref` and `commit` a task ran, and passing
  that `repo` back runs the same commit again.
- **The server logs one line per tool call**, as JSON from the logger `meshive_mcp.requests`: the tool, the HTTP status,
  the time it took, the client's user agent and, when the call failed, `tool_code` with the reason. Arguments, results
  and error texts are never logged.
- **Why a pod can't be reached, and what helps.** `pods` adds `status_notes` while something is wrong: its machine or a
  network storage is disconnected, Meshive blocks its connections, the app in it doesn't answer, uploads stopped, its
  machine is being removed, or its credit ran out. It also shows the pod's GPU, vCPU and RAM, and for one pod its image,
  start command and the names of its variables, never their values.
- **Previews and answers say what is lost.** `delete_pod` names the pod's own disks, the files not uploaded yet and the
  volumes that stay billed; `stop_pod`, `restart_pod`, `stop_task` and `set_auto_stop` say what they erase; `start_pod`
  says when the console's Move everything would keep the files.
- `watched_folders` says whether each folder is really saved: files still waiting or failed, why, uploads on hold, and
  the folders a stop would empty.
- `account` shows when a depleted account's pods and volumes are deleted (`credit.deletion_scheduled_at`), and `assets`
  when its stored assets are.
- `submit_task` asks with the compute cost of the full run and the hourly price of its disks instead of "an amount that
  depends on the machine".
- `pods` with `include_metrics` warns from 75% of the system disk, and `machines` says which folders of a full system disk
  must never be deleted.
- `disk_move` and `is_moving` report a pod or volume that is moving to another machine with its disks.
- **`tasks` says why a task hasn't started**, in `start_progress.message`, and when waiting won't help (an image that
  doesn't exist). `stopping` marks one that is still shutting down and billed, and `refund_note` says what is refunded after
  a failure on Meshive's side. When an output filter is why nothing was saved, the summary says so.
- Previews warn before the yes: no credit left or the spending limit reached, a stopped pod whose next start moves it,
  and the access keys a port change deletes. An asset whose token was deleted is refused up front.
- `pods` says which saved folders the last stop couldn't keep, and with `include_assets` which attached assets have no files
  and what they need (`failure_help`). `pod_history` tells a pod that filled its own disk from a machine that ran low
  (`evicted_by`).
- `connect_storage` says where the volume is, that files outside it don't last, and why a storage can't be opened.
  `storages` shows a volume Meshive is updating.

### Changed

- `stop_pod` and `restart_pod` are marked destructive, so clients that ask before such tools do. They still take no
  `confirm`.
- Errors say what fits the reason where they said "fix the arguments and retry" or "check the list tool": no machine
  free, a storage or machine that is offline or being updated, a pod that is moving, starting or unreachable, the limit on
  storage connections, an asset still uploading, blocked or unpaid, the Personal space, and a workspace without a billing
  owner.
- An offline machine's `include_metrics` leaves `metrics` null with the reason instead of failing the whole call.

- An internal port's `readiness` is `unchecked`, not a `preparing` that never ends.

### Fixed

- Statements that were wrong: an imported asset without `asset_type` is a model, it isn't guessed; output assets can change
  type; folders on network storage aren't uploaded; a pod waiting for a machine starts by itself after an edit; an expired
  direct link isn't a token problem; the console's button is Edit and resubmit, not Re-run.
- **Asking for a preview no longer does the write.** Tools without a confirm step ignored `confirm`, so
  `stop_pod(confirm=false)` stopped the pod. They now refuse a call that passes it (`no_preview`) and send nothing.
- Statements that were wrong: model set files are downloaded when the pod starts, billed, not "before the pod is
  created"; a deploy without a free GPU under the cap is refused, it doesn't wait; the cap covers GPU time, not storage;
  `private` has no effect on a Hugging Face repo that exists; an asset in use is released by `remove_pod_asset`, not by
  stopping the pod; a new token doesn't revive assets of a deleted one; removing a saved folder can empty it; task logs
  don't need `flush=True`.

## v1.21.0

Needs `meshive` 1.19 or later.

### Added

- **`change_pod_assets` takes assets out of a pod and puts others in as one change**: swapping a model, changing a whole
  model set, or replacing the last asset of a folder the template needs. All of it is accepted, or none of it, with at
  most one restart. The preview lists what goes, what comes, where, and the input volume's price.
- **`remove_pod_asset` removes what the pod was deployed with**, not only assets added later, and works on a stopped
  pod. `pods` with `include_assets` shows how an active one can go in `removal` (`live`, `restart`, `next_start`, null
  when it can't now), and the preview's `effect` says when the files are deleted.
- **A restart is asked for, never assumed.** When a removal needs one, the answer is `restart_required` and the agent asks
  the user before it passes `restart=true`. The question says that the pod's running programs stop, and warns when the
  pod's start command names the asset's folder.
- New answers: `folder_needs_asset` (replace it with `change_pod_assets`), `restart_not_started` (nothing changed) and
  `placement_has_no_folder`.

### Changed

- **A task can run for 15 minutes to 48 hours.** `max_duration` of `estimate_task` and `submit_task` takes 900 to 172800
  seconds, where it took 3600 to 86400. The default is still 3600.
- `tasks` says that `failure_stage` is "fetch", "install" or null; a task that fails in its own script has null, not
  "run".
- `slot_filled` points at `change_pod_assets`, and `part_of_pod_configuration` is left for the few changes only
  `update_pod` can make.
- **`set_watched_folders` says what a change to the saved folders does.** The preview names the starting size and price of
  a new disk when saving the folder adds one, and `confirm` is needed then. Removing a folder only stops uploads; the
  preview and `next_step` say what stays on the pod.

### Fixed

- **`storages` and `connect_storage` no longer say that plain storage always has an access pod running.**
  `downloader_state` "missing" means there is no access pod right now, not that the volume is broken; `connect_storage`
  starts one, for plain and encrypted volumes alike.
- **A move says which folders it deletes.** Moving a pod to another machine (`start_pod` with `any_node` or
  `wait_any_node`, `update_pod` with `allow_node_migration`) also deletes the folders its template keeps on their own
  disks, such as `/outputs` or ComfyUI's models. The previews named only the scratch disk, so a user could agree to a
  move without hearing about those folders. A new `move_deletes_folders` warning says so (past three folders it names
  the output ones and counts the rest) and `folders_deleted` lists them all. A pod that has only folders needs
  `allow_data_loss=true` in the preview too, as the API already asks.
- **`pods` lists the folders a move deletes.** `folder_disks` has the paths of the template's folders on their own disks,
  next to `scratch_disks`; without it a ComfyUI pod looked as if a move deleted nothing. The key is left out when the
  server doesn't send it.
- **An accepted move names what it deletes.** After `allow_data_loss=true`, `start_pod` (`any_node`, `wait_any_node`) and
  `update_pod` (`allow_node_migration`) return the paths in `deleted_if_moved`, and `next_step` says to tell the user. A
  confirmed call made without a preview named none.
- **`rental_type` says what a reclaimed spot pod loses**: it moves to another machine and loses its scratch disk and
  template folders.
- The guides from `guides` match the Meshive plugin 0.2.5, which says the same about moves and spot pods.

## v1.20.1

Needs `meshive` 1.18 or later.

### Changed

- The guides from `guides` match the Meshive plugin 0.2.4. The `meshive-pod-deploy` guide tells the agent that `gpus`
  and `cpus` list each machine's region, CUDA version, uptime and network speed and filter on them, and that only
  `min_cuda` on `estimate_pod` and `create_pod` is enforced when the pod is placed. The `meshive-migrate` guide maps
  Vast.ai offer search filters to the same filters.
- The `meshive-migrate` guide names **Credentials > API keys**, the new name of the SDK & CLI keys tab.

## v1.20.0

Needs `meshive` 1.18 or later.

### Added

- **Machine details and filters on `gpus` and `cpus`.** Each item's `machines` lists the machines behind it: what one
  pod can get there, the host's `region`, the highest `cuda` its GPU driver supports, `uptime_percent` and measured
  `download_mbps`/`upload_mbps`. Both tools take `region`, `min_uptime`, `min_download_mbps` and `min_upload_mbps`, and
  `gpus` also `min_cuda`. The filters narrow the list only.
- **`create_pod` and `estimate_pod` take `min_cuda`** ("12.8"): the GPU pod is placed only on machines whose GPU
  driver supports that CUDA version or later, and an edit keeps it.
- **`ssh_access` reports the pod's SSH host keys.** `key_login.host_keys` lists them and `key_login.known_hosts` has
  them as known_hosts lines (`[host]:port <type> <base64>`); both are null when the server doesn't report them. With
  those lines in a known_hosts file passed as `-o UserKnownHostsFile=<file> -o StrictHostKeyChecking=yes`, ssh, scp
  and sftp check the host without the "authenticity of host can't be established" question, which an agent without a
  terminal can't answer.

### Changed

- **`run_command` says how to bring files into a pod.** Its description and two of its errors point to the right way
  by where the file is, instead of a file's contents sent in pieces through many calls: small text in one command;
  files on the user's computer with `meshive cp` (the CLI, over the user's SSH key) from the agent's own terminal, or
  with `upload_asset` and then `curl` of the download link inside the pod. A command over the length limit is now
  `command_too_long`, and a rate-limited `run_command` adds the same advice to its wait.
- **Storage prices per GiB-month show the full price.** `price_per_gb_month_display` and `storage_per_gb_month_display`,
  and the previews that name the price, use up to 4 decimals like the console: $0.015 was shown as "$0.02".
- **The wait on `rate_limited` is the server's.** It comes from `Retry-After`, or from the error body when that header
  is missing, rounded up. The account's limit on commands running at once is its own code, `too_many_commands`: it
  ends when a command finishes, so it says to wait for one instead of a number of seconds.
- **`start_pod` says the compute rate is set again at start.** A stopped pod takes the current rate for its hardware when
  it starts, so the `confirm=false` preview says billing resumes at today's rate and shows the last rate for reference.
- **Storage that a pod uses.** The error when it can't be deleted no longer suggests stopping the pod, since a stopped
  pod still holds its storage: detach it from the pod or delete the pod.
- **Key messages point to the console's API keys tab.** The `invalid_api_key` next step and the README
  name **Credentials > API keys**, the new name of the SDK & CLI keys tab. The same key works
  for the SDK, the CLI and the REST API.

## v1.19.0

Needs `meshive` 1.17 or later.

### Added

- **Which app asks for which sign-in value.** `pods` says in `connect_credentials` which ports' apps ask for a value
  (`used_by_ports`): on a ComfyUI pod the password is for Jupyter and VS Code, not for ComfyUI. null means the template
  doesn't say. `templates` shows the same for a template's variables, and `save_template` takes `"used_by_ports"` in an
  `env` item.

### Changed

- **`maintenance_window` says cancelling emails the affected workspaces.** The preview, the tool description and the
  next step after `"cancel"` say that the workspaces with pods or storage on the machine are emailed that the window is
  cancelled (not when its end time has already passed). Before, they said no cancellation email was sent.

## v1.18.1

Needs `meshive` 1.16 or later.

### Changed

- **`add_pod_asset` keeps a linked asset for a stopped pod's next start.** An asset linked from Hugging Face, CivitAI or
  a URL is no longer refused on a stopped pod before the server is asked: the server keeps it, and the pod fetches it
  from its source before it starts (the preview says so). If the download fails, the pod still starts and the row in
  `pods` with `include_assets` shows why. A Meshive server that keeps linked assets only for running pods answers
  `pod_not_running`, with a next step to start the pod or use `update_pod` `add_input_assets`.

## v1.18.0

Needs `meshive` 1.16 or later.

### Added

- **Monthly spending limit.** `spending_limits` shows a limit and what has been charged this month (a UTC calendar
  month), and `set_spending_limit` sets, changes or removes it, with `confirm` like other writes (the preview says when
  the new limit is already reached, which would stop running work at once). Without `workspace` both work on the user's
  **account** limit (what everything they pay for adds up to), not their Personal space; with it, on one space's limit,
  which only its billing user can change. At 100% with `stop_at_limit` on (the default), running pods stop (files kept),
  servings pause and running tasks stop, and new pods, tasks and servings are refused until the month resets or the limit
  is raised; storage keeps billing and nothing is deleted. With `stop_at_limit` off it only emails, at 50%, 80% and 100%.
- **The error `spending_limit_reached`** (a new pod, task or serving refused by a limit), with `scope` (`workspace` or
  `account`) and a `next_step`: raise or remove the limit with the user's consent, or wait for the reset. It is not
  `insufficient_credit`, since adding credit doesn't help. Needs a Meshive API server that has spending limits; an older
  one answers these tools as unsupported.
- **Pod auto-stop.** A pod can stop itself, the way `stop_pod` stops it (pod billing stops, attached storage stays
  and is still billed): a time stop for one run, after some minutes or at a time, and an idle stop kept across runs,
  after some minutes with no GPU, CPU, disk or network use. A 2-minute warning comes first.
  - New tool `set_auto_stop` (102 tools now) sets, changes or turns off a pod's auto-stop without restarting it
    (`stop_after_minutes`, `stop_at` with a time zone offset, `idle_stop_minutes`, `timer_off`, `idle_off`), and
    `keep_running_minutes` postpones a coming stop like the console's Keep running button. It takes no `confirm`, like
    `stop_pod`: it only ends billing sooner, and turning it off or postponing it leaves a running pod running.
  - `create_pod` and `estimate_pod` take `stop_after_minutes`, `stop_at` and `idle_stop_minutes`; the preview says
    when the pod would stop itself.
  - `pods` shows `auto_stop` while it is on: the next stop (`stop_at`, `stop_kind`), the time stop and the idle stop,
    and for one pod what it saw in use (`idle_signals`).
  - When auto-stop is turned off on Meshive, or the server or SDK predates it, the answer is `auto_stop_unavailable`
    and nothing is created or changed: an agent never goes ahead without auto-stop on its own. Values out of range
    answer `invalid_auto_stop`, a time stop on a stopped pod `auto_stop_pod_stopped`, and a pod that auto-stop is
    stopping right now `auto_stop_firing`.

## v1.17.0

Needs `meshive` 1.15 or later.

### Added

- **Every tool takes a name or an id.** Servings, tasks, assets, machines, models, templates, webhooks, inference and
  access keys, saved tokens, buckets, registry logins, secrets and invites (by email) can be given by the name the
  console shows, as workspaces, pods and storage already could. A name that matches nothing or more than one thing is
  refused with the candidates. With `confirm=true`, the resource a tool changes still has to be given by the id the
  preview returned, because a name can move to another resource in between.
- **The old name of a renamed workspace gets an answer.** The call stops with `workspace_renamed` and says the new name.
  A name that changed by itself (a number added when the user joined a workspace with the same name, or a workspace that
  became the Personal space) still works, unless another workspace of the user has that name now.

### Changed

- **With OAuth, a pod's or task's secret values are hidden in what it printed.** In `run_command`, `command_status` and
  `logs` (pods, tasks and servings) the server replaces each value of the workload's secret variables with `***`, and
  `hidden_secrets` names the variables; a pod's exit messages in `pods` and a failure's output in `transactions` are
  hidden the same way. The user sees the values in the signed-in console. A connection made with an API key gets the
  output unchanged. Only a value printed as it is gets replaced: one printed in another form (encoded or split) is not
  recognized, values shorter than 6 characters are left as they are, and a pod that has not restarted since a saved
  secret was changed still holds the old value, which is not hidden.
- **An omitted `workspace` is the Personal space.** With several workspaces these tools used to ask, and with a Personal
  space not used yet they went to the other workspace. Create previews keep naming the workspace and who is billed, and
  list tools keep listing every workspace.

## v1.16.0

Workspace secrets: an API key or token the user saved once in a workspace is used by name in an environment variable
instead of being pasted again. Tool names are unchanged; `source_credentials` and `delete_credential` take a new
`kind`, `secret`.

- `source_credentials` lists the workspace's saved `secrets` by name (`secret_id`, `used_by` counts, when the value
  last changed; never the value), for workspace admins and billing members. With `kind="secret"` it shows the pods,
  tasks and templates whose env uses one. For a Hugging Face token it now also lists the pods, tasks and templates
  whose env points at it and the serving models registered with it (`models`).
- `delete_credential` deletes a saved secret (`kind="secret"`). Its preview, and the preview for a Hugging Face token,
  say what reads the value every time it starts and will fail to start from then on, and that running pods and
  servings keep the value they started with.
- The `env` of `create_pod`, `update_pod`, `submit_task` and `save_template` takes `"{{secret:NAME}}"` or
  `"{{hf_token:ID}}"` as a value; such a variable is secret by itself. `save_template` accepts a reference on a secret
  variable, which it otherwise refuses to take a value for.
- A reference is a name, not the value, so it is shown where secret values are hidden: in a template's env (with
  `secret_ref`: what it points at and whether it was deleted), in a task's `env` (with `env_secret_refs`), and in
  OAuth results. Every other secret value stays hidden as before.
- `servings` explains the new `scale_up_block_reason`, `hf_token_missing`, and `register_model` says that a model
  registered with a saved token points at it.
- The instructions tell agents to pass a saved secret by name instead of asking the user for its value. Saving and
  replacing a secret's value stay in the console.

With an SDK or server from before workspace secrets, `secrets` is null with a note and the new `kind` answers
`not_supported`; everything else works as before.

Flexible storage size: storage that starts at 10 GiB, grows as it fills and is billed at its current size.

- `create_storage` takes `size_mode="flexible"` instead of `size_gb`, and an optional `max_size_gb`. The preview
  shows the starting price and says the price rises as the storage grows.
- `update_storage` takes `size_mode` ("flexible" or "fixed") to switch a storage either way without changing its
  size, `max_size_gb` to change a flexible storage's max size and `no_max_size` to remove it.
- `create_pod`, `estimate_pod` and `update_pod` describe `size_mode`, `max_size_gb` and `delete_with_pod` in
  `local_volumes`; `storages` explains `size_mode` and `max_size_gb`.
- `create_storage` leaves `usage_warning` to the server's default when it is omitted (on at 90% full, on servers
  that turn it on by default); `usage_warning=false` turns it off.
- New error codes: `flexible_size_unavailable` (the server, or the SDK this server runs, doesn't offer flexible
  storage), `flexible_size_set` (`size_gb` on flexible storage), `invalid_max_size` and `max_size_needs_flexible`.

## v1.15.1

When a request fits a machine that is installing a short software update, the API now answers 503 with
`detail.code: "node_updating"` and a `detail.retryAfter` of about a minute. Tool errors say so and wait the server's
`retryAfter` (at most 60 seconds) instead of the generic 30 seconds, and `start_pod` previews explain the
`node_updating` reason the same way. Tool names and arguments are unchanged.

## v1.15.0

Every account now has a Personal space, a workspace only the user can use (`personal: true` in the `workspaces`
list). When `workspace` is omitted and the user has only one workspace (a new account has only Personal), tools use
it. With several, tools that act on one workspace return `needs_input: "workspace"` with the list, Personal first, so
the user always chooses where a resource goes; list tools list every workspace. A Personal space added next to
workspaces the user already had is left out of the `workspaces` list until something is created in it;
`workspace="Personal"` still reaches it, and so does the old name of a workspace that became Personal. The previews of
`create_pod`, `create_storage`, `deploy_serving` and `submit_task` say where the resource goes and who is billed (for
example "in your Personal space (billed to you)"), with `workspace_name`, `personal` and `billed_to` fields. On a
server without Personal spaces, tools behave as before.

The `meshive-migrate` guide from `guides` matches the Meshive plugin 0.2.3: a Hugging Face model is left out of the
upload by the files its snapshot links point to, so the newer cache layout is no longer uploaded in full; the agent
waits through long steps itself, at most 3 minutes at a time, and every step that creates, restarts or deletes
something waits for a yes to its own preview; for ComfyUI it names only the custom nodes the Meshive pod lacks.

Tool names and arguments are unchanged. Built on the `meshive` Python SDK 1.12, as before; with an SDK that can list
a left-out Personal space the server uses it, otherwise it asks the API directly.

## v1.14.4

`host_install_command` now reports the server's refusals with their own error codes instead of `invalid_request`,
whose advice to fix the arguments and retry was wrong for them: `host_approval_required` (the user applies in the
console's Host dashboard), `host_application_under_review`, `hosting_not_available`, `registration_closed`,
`storage_hosting_not_available`, and the install limits `too_many_pending_installs`, `daily_install_limit_reached`
and `machines_still_setting_up`. Each says not to retry and what to tell the user. The tool no longer offers storage
machines unasked: storage hosting is by invitation.

Tool names and arguments are unchanged. Built on the `meshive` Python SDK 1.12, as before.

## v1.14.3

The `meshive-migrate` guide from `guides` matches the Meshive plugin 0.2.2. Before it packs data, the agent checks
that the migration key is in its environment and gives one way to set it; while the upload runs it reports progress
about every 3 minutes; public models with an exact source are downloaded again on Meshive and checked against the
source's checksums instead of being uploaded. A new guide, `meshive-migrate/comfyui`, maps a Runpod or Vast.ai
ComfyUI to Meshive's official ComfyUI template.

Tool names and arguments are unchanged. Built on the `meshive` Python SDK 1.12, as before.

## v1.14.2

The `meshive-migrate` guide from `guides` matches the Meshive plugin 0.2.1: when an agent packs and uploads data
over SSH, the upload runs on the source machine on its own, so a dropped SSH connection no longer stops it, and the
agent checks on it every few minutes and cleans up its temporary files when it ends.

Tool names and arguments are unchanged. Built on the `meshive` Python SDK 1.12, as before.

## v1.14.1

`export_asset`, `save_template`, `cancel_inference_request` and `roll_inference_key` are now marked destructive
(`destructiveHint`), so clients can ask before running them: an export overwrites objects with the same names in the
bucket folder, saving a template replaces its settings, cancelling stops a running request, and rolling a key ends
the old value. What the tools do is unchanged.

Tool names and arguments are unchanged. Built on the `meshive` Python SDK 1.12, as before.

## v1.14.0

New read-only tool `guides`. It serves the same agent skills the Meshive plugin ships (`meshive`,
`meshive-pod-deploy`, `meshive-pod-doctor` and `meshive-migrate`), their reference documents, a helper script, and
`meshive-server-rules`, this server's full instructions. Call it with no argument to list the guides, or with
`guide_id` to read one. It works without signing in, so a client that only connects the server reads the same skills
as one with the plugin installed. Every answer says which plugin commit the guides come from (`plugin_commit`, with
`plugin_version`) and which server version is answering (`server_version`), so you can tell when they are out of
date.

The server instructions now follow their spending rules with a `Guides:` section that points to the tool. Some
clients cut long instructions: the first three rule sections now fit within 2,048 characters and the part kept within
4,096, and `meshive-server-rules` returns the full text to clients that cut it.

Key errors (`invalid_api_key`, a missing key, a key without write scope) and the `activity` tool point to where the
console keeps keys now: **Credentials → SDK & CLI keys**, with each key tab's activity under **History**. The README
says the same, and that OAuth connections are revoked under **Credentials → OAuth keys**.

Tool names and arguments are unchanged except the new `guides` tool. Built on the `meshive` Python SDK 1.12, as before.

## v1.13.0

Every argument of every tool now has its own description in the tool's input schema, where clients show it; before,
most formats were only in the tool description. The rule for `operation_id` moved from the end of each write tool's
description into that argument's description. Input schemas no longer carry generated titles, and tools no longer
publish an output schema that allowed any object; results still carry `structuredContent`.

A serving replica that is still being set up without a pod shows its stage in the console's words in `servings`
(for example "Booting instance & pulling image" instead of `allocated`), and `logs` says which stage such a replica
is in when it has no log to read yet.

Tool names and arguments are unchanged. Built on the `meshive` Python SDK 1.12, as before.

## v1.12.0

`ssh_access` now also tells you whether you can log in to the pod with your own SSH key, and when you can, gives you
the `command` for it. Unlike the password, that command isn't a secret. The one-time password still comes with the
answer, so you can fall back to it if your key isn't accepted. For a stopped pod, or one still waiting for a machine,
no password is issued: `ssh_access` says to start the pod or to wait until it runs.

`account` with `include_ssh_keys` lists the SSH keys registered on your account: name, type and fingerprint. The
agent can't add or remove SSH keys; you do that in the console under Credentials or with the `meshive` CLI.

Built on the `meshive` Python SDK 1.12, which this release needs. Tool names are unchanged; `account` has one new
argument, `include_ssh_keys`.

Your private key never leaves your computer: neither tool asks for it or returns it.

## v1.11.1

`account` with `include_referral` now describes the usage-based referral reward: a share of what each person you
refer spends, for a set number of months, with the conditions that apply.

Requests made over OAuth are now identified as coming from this server, so they show as MCP in API key history and in
action emails, the same as requests made with an API key.

Tool names and arguments are unchanged.

## v1.11.0

Assets can be renamed, retyped and deleted, whole or file by file, and the assets tool shows more of what an asset
is and where it came from. Built on the `meshive` Python SDK 1.11, which this release needs. There are 27 new tools;
existing tool names are unchanged.

Inference requests can be listed and canceled, webhook endpoints listed, saved, tested and deleted, and inference
keys listed, created, rolled and revoked; the shared model catalog is listed by `models`.

Assets can be made from a connected bucket (a folder or picked objects) and files copied out of a bucket folder
into Meshive storage; saved credentials show what uses them and can be deleted, and a workspace's default output
bucket can be changed.

A pod's state history, timeline and recent alerts can be read; a member can be removed and an invitation canceled;
a workspace's daily charges and shared-serving earnings are in `billing_history`; and the account shows its referral
link and email preferences and can change its display name. A hosted GPU machine's fan curve and live fan
readings can be read, and its fan curve set.

Files can be listed one by one, exported and added to a collection; assets can be added to and removed from a running
pod; custom templates can be saved and deleted; servings can change their output bucket and idle-capacity sharing;
tasks can run a project, use a private image and pick their output bucket, and finished tasks can be deleted.

The read tools also show what the console shows: how a task was submitted and what it costs per hour, a task's
input download log, a serving's replicas, failures and live numbers and the logs of its replicas, a workspace's host
maintenance and host conversations, a machine's price, setup and hardware, which API key is in use, a volume's
maintenance and access pod, and a template's full spec.

### New

- `update_asset` renames an asset or changes its type (dataset, model, adapter, checkpoint, config or file). It needs
  no `confirm`. Output assets keep their type, and no asset can be made an output. A name that another asset already
  has fails with `name_taken`, whose `next_step` says that the other asset may be one the catalog added, which the
  assets list hides unless `include_catalog=true`.
- `delete_asset` deletes a whole asset and takes `confirm`. The preview shows the asset's name, type, size, file
  count and where it is used, what deleting does (files in Meshive storage are removed for good; a linked asset only
  loses the link; objects in the user's bucket stay; a task's output links stop working) and, for Meshive storage,
  `storage_freed_gib` and `monthly_storage_saving` with its `_display`. An asset that is frozen, in use, merged or
  purged is refused already at the preview (`asset_frozen`, `asset_in_use` with `active_usage_contexts`,
  `asset_not_editable`), and an asset that is already deleted says so. A running pod still saving into the asset
  fails with `upload_in_progress`.
- `delete_asset_files` deletes some files of assets, chosen by `file_ids` (up to 1000, from any assets of one
  workspace) or by `asset` with `paths` globs. Its preview counts the matched, deletable, blocked and missing files
  and shows their size, up to 20 sample paths and, for Meshive storage, the monthly storage saving. It returns an
  `expected_file_count` that the confirmed call passes back: the files are matched again on confirm, and if the
  count changed nothing is deleted (`selection_changed`). Selecting every file of a collection is refused with
  `whole_asset_delete_required`, which points to `delete_asset`. When some selected files will be skipped (their
  asset is frozen or in use), the preview shows the size of every selected file as `selected_size_bytes`, leaves
  `size_bytes` and the storage saving out, and its question says the size includes the skipped files. The answer
  lists the files deleted, skipped and failed, lists ids that name no file of the workspace as `not_found` (not to be
  retried), and says when an asset went with its last file (`asset_deleted`).

- `buckets` lists the S3-compatible buckets connected to a workspace (`bucket_id`, label, provider, bucket, default
  prefix, `verified`, `is_default_output`; never the keys or the endpoint) and `default_output_bucket`, where task
  outputs go by default. With `bucket` it browses one folder level (`folders`, `objects`), paged with an opaque
  cursor tied to its `prefix`. A bucket the saved keys can't read fails with `bucket_access_failed`.
- `asset_files` lists files: one asset's files with `asset` (narrowed by `paths` globs, `media_kind`, `file_type`), or
  a workspace file view with `kind` (model, adapter, checkpoint, config, file, output; narrowed by `search` and
  `include_catalog`, and the output view also by `pod` and `task`). Each file has `file_id` and `asset_id` for
  `delete_asset_files` and `download_links`, and `pickle_flag` and `detected_format` (a workspace view from a server
  that doesn't check files leaves them out, and the note says so).
- `export_asset` copies an asset kept in Meshive storage to a connected bucket (`bucket`, `prefix`) or to a Hugging
  Face repo (`hf_repo`, `hf_token_id`, `private`, `path_in_repo`), and takes `confirm`. The preview shows the
  destination (with the repo URL and its visibility), the size and the warnings: objects with the same names are
  overwritten, a Hugging Face repo that doesn't exist is created (a public one says PUBLIC), the license is the
  user's responsibility, and the daily export allowance of accounts without a completed payment. Assets in the
  user's bucket or linked from a source fail with `export_not_supported`, one that isn't active with
  `asset_not_ready`. Nothing reports when the copy finishes.

- `add_pod_asset` adds an Asset Hub asset, or some of its files (`paths`, `strip_prefix`), to an existing pod
  without restarting it, like the console's Inject, and takes `confirm`. `role` is one of the pod's input slots
  (omitted: the slot `target_dir` is in, or the pod's only slot; several slots fail with `role_required`). A running
  pod gets it within moments; a stopped pod keeps the request for its next start (`mode` `next_start`; an asset
  linked from its source is refused there). The preview shows the slot, the selected file count and size, the row it
  replaces and the input volume's current price; `retry` adds a failed row again with the same files. New errors
  include `no_input_slot`, `invalid_target_dir`, `pod_cannot_receive_assets`, `slot_filled`, `placed_elsewhere`,
  `part_of_pod_configuration`, `injection_in_progress`, `already_connected`, `placement_conflict`,
  `source_token_missing` and `asset_usage_blocked`.
- `remove_pod_asset` takes an asset out of a pod without a restart (`connection_id` from `pods` with
  `include_assets`), and takes `confirm`: an active asset's files are deleted from the pod, a download in progress is
  stopped, a failed row is cleared (also on a deleted pod). Assets that are part of the pod's configuration are refused with
  `part_of_pod_configuration`, which points to `update_pod`; a row still settling fails with `placement_busy`.

- `save_template` creates a custom pod template in a workspace (`name`, `image`, `description`, `command`, `env`,
  `ports`, `volume_mounts`, `semantic_paths`, `registry_login_id`) or changes one (`template_id`, only what changes;
  each list replaces the stored one and the answer lists `removed_envs` and `removed_ports`). It needs no `confirm`.
  Creating reads the image first, and nothing is saved if it can't be read. Public ports are saved locked unless
  `lock_public_ports=false` or a port's `"locked": false`; the answer lists `locked_ports` and `open_ports`. A
  secret variable with a value is refused with `secret_value_not_accepted` before anything is sent, a changed image
  with `image_change_not_supported`, more ports than a template can have with `too_many_ports`.
- `delete_template` deletes a custom template and takes `confirm`. The preview shows the template and the pods made
  from it, which keep running with their settings; official templates are refused with `not_found`.

- `delete_tasks` deletes up to 20 finished tasks and takes `confirm`. The preview reads each task and says what will
  happen to it (`will`: delete, skip_running, skip_uploading or not_found) and that output assets and billing history
  stay while the task's script, requirements, env and args are erased. A confirmed call needs the workspace id; the
  answer lists `deleted` and `skipped` (with a reason: not_found, active, finalizing or uploading), and its next_step
  says what to do about each reason.
- `cancel_task_upload` stops saving the rest of a finished task's outputs while they upload, and takes `confirm`. The
  preview shows how far the upload got; files already uploaded stay and become an asset. A task whose outputs aren't
  uploading fails with `nothing_to_cancel`.

- `inference_requests` lists a workspace's inference requests (the queued jobs that async calls to a serving create),
  newest first, filtered by `status` and `modality`, or shows one by `request_id` with `download_urls` for a succeeded
  request's outputs (about an hour each). Each request has who sent it, the inference key it used, where its result
  is stored (`output_bucket` is "Meshive storage" for a result Meshive keeps, or the name of the user's own bucket;
  no storage provider code), `error_code` and `error_message` (marked as untrusted) and `cancelable`. Only the newest 200 are read;
  the list says `truncated` when it hit that.
- `cancel_inference_request` cancels a queued request. It needs no `confirm` (nothing ran, and its reserved credit is
  refunded). A request that isn't queued fails with `request_not_cancellable`, an unknown id with `request_not_found`.
- `webhooks` shows a workspace's webhook endpoints (`kind="endpoints"`, or one with `webhook`), what was sent to them
  (`kind="deliveries"`, filtered by `webhook` or `request_id`; one delivery's `request_body` with `delivery_id`) and
  the event catalog (`kind="events"`). Webhook URLs are masked everywhere: a Slack or Discord URL's path becomes "…",
  and the query string and userinfo of every URL are left out (`url_masked`).
- `save_webhook` creates or changes a webhook endpoint (URL, event types, label, on/off) and can send it a test event
  (`send_test=true`). Creating one, changing its URL, adding event types or turning it back on takes `confirm`;
  renaming, removing event types, turning it off or only testing doesn't. A Slack or Discord URL, or a URL with a
  user name or password, is refused before anything is sent (`secret_url_not_accepted`): those are secrets the user
  adds in the console. A URL that isn't https fails with `invalid_webhook_url` before anything is sent, and a preview
  refuses event types the event catalog doesn't list (`invalid_argument`). Other new errors: `webhook_disabled`,
  `webhook_not_found`, and `delivery_not_found` for an unknown `delivery_id`.
- `delete_webhook` deletes a webhook endpoint and takes `confirm`; its delivery history stays, without a
  `webhook_id` (read it unfiltered or by `request_id`). A repeated confirmed call for an endpoint that is gone fails
  with `webhook_not_found`, whose next_step says a retry of a delete that went through finds it already deleted and
  `operation_status` shows it.
- `inference_keys` lists a workspace's inference API keys (never their values): your own, or every key of the
  workspace for an admin or billing member, with who made each one. `expired` says whether a key's `expires_at` has
  passed; the server's `status` doesn't reflect expiry.
- `create_inference_key` and `roll_inference_key` create a key or replace one's value and take `confirm`. The value
  is in the confirmed answer only (`inference_key`), like a port access key's. A key doesn't expire unless
  `expires_in_days` is given, and it keeps working after the Meshive API key used to make it is revoked or expires;
  the previews and the confirmed answers of both tools say so (a rolled key keeps its expiry). A roll gives the key a
  new id, and its old value stops working at once. Both previews refuse a member who isn't an admin or billing member
  (`forbidden`). An unknown or already rolled key id fails with `inference_key_not_found`, and an answer that lost
  the value with `inference_key_value_missing`. Neither keeps an
  operation record: a call without a clear answer fails with `inference_key_outcome_unknown`, whose `next_step` says
  to read `inference_keys` instead of calling again. Only the key's creator can roll it
  (`inference_key_not_rollable`).
- `revoke_inference_key` revokes a key and takes `confirm`: your own, or any key of the workspace as an admin or
  billing member.
- `delete_credential` deletes a saved Hugging Face token, CivitAI key or container registry login, or removes a
  bucket connection (`kind` hf_token, civitai_key, registry_login or bucket; `credential_id`; `workspace` is required
  and must be the id on confirm), and takes `confirm`. The preview shows what uses it: the assets linked with a token
  or key and the pods using them, the templates, pods and tasks of a registry login, or a bucket's registered assets,
  running pods and tasks and whether task outputs go there by default (then with the Meshive storage price they go
  back to). Removing a bucket connection deletes nothing in the bucket; files registered from it stay readable by
  pods and tasks. An id that isn't there fails with `credential_not_found`; a bucket connection that is already
  removed answers `already_removed: true` without a preview (removing it again would do nothing), and so does a
  confirm with a new `operation_id`; the same `operation_id` as the confirm that removed it gets that first answer.
- `set_default_output_bucket` chooses where a workspace's task outputs go by default: a verified `bucket_id` from
  `buckets`, or `"managed"` (Meshive storage, whose price the preview names). It takes `confirm`; `workspace` is
  required and must be the id on confirm. A call that changes nothing answers `changed: false` without a preview (a
  confirmed one then sends nothing); an
  unverified bucket fails with `bucket_not_verified` before the preview.
- `pod_history` shows a pod's history like the console's State history tab, newest first: the container exits the
  system detected (`cause`, a fixed `summary`, `oom_kind` ram or vram) and the actions taken on it (`action`,
  `action_status`, `action_log`); `kind` "system" or "action" keeps one. `include_timeline` adds how long the pod was
  running, waiting and terminated in a `since`/`until` window (a bound that isn't a date or an ISO 8601 time fails
  with `invalid_argument` naming it). Without `pod` it lists recent alerts across the
  workspace's pods, or every workspace the user manages with `workspace="all"` (`unread_only`; the newest 200,
  `truncated`). It needs the admin or billing role (`forbidden` says that `pods` still shows the last exits). Each
  entry's `message` is what the container printed and is marked as untrusted.
- `remove_member` removes a member (`user`, their email) or cancels an invitation (`invite`, an `invite_id`) and
  takes `confirm`; `workspace` is required and must be the id on confirm. The preview names the member's role and the
  keys that keep working after the removal: their inference API keys and the port access keys they created. You
  can't remove yourself, the only admin or the billing owner: `member_not_removable` says which, before any preview.
  An unknown invitation fails with `invite_not_found`. Inviting people and changing roles stay in the console.
- `update_account` changes the account's display name (`username`, 1-64 characters). It needs no `confirm`; the
  current name changes nothing (`changed: false`), and a name the server doesn't allow fails with
  `invalid_argument`.
- `set_fan_curve` sets a hosted GPU machine's fan curve, like the console's Fan curve tab: `mode` "default"
  (Meshive's curve), "custom" (`points`, [temperature °C, fan %] pairs) or "driver" (the NVIDIA driver controls
  the fans). It takes `confirm`: the preview has the server check the curve and shows the current and the new
  curve (with the saved custom points: `points` given with another mode replace them, and the question says so), how
  many client pods run on the machine and warnings (a driver curve, a custom curve, an offline machine); a curve the
  server refuses fails there with `invalid_fan_curve`, as do a custom curve without points and points that aren't
  pairs, and a machine without GPUs with `not_gpu_machine`. A saved curve the machine couldn't take at once answers `applied: false`: it picks it up
  within about 5 minutes or when it reconnects.

### Changed

- `machines` takes `include_fan` (one GPU machine only; `invalid_argument` without `machine`): `fan_curve` (mode,
  the points the machine follows, the saved custom and the default curve, revision and the `limits` a custom curve
  must keep) and `fan_status`, each GPU's temperature and fans read from the machine now, whose errors are machine
  text. While the machine is offline or its agent doesn't answer, `fan_status` is null with `fan_status_error`
  (`machine_offline` or `fan_status_unavailable`). A machine that isn't a GPU machine gets null with `fan_note`.
- `delete_workspace` and the `workspace_not_empty` error name the tools for the last blockers: `delete_credential`
  for saved credentials, `delete_webhook` for webhooks, `revoke_inference_key` for inference keys (an admin can
  revoke every key of the workspace) and `remove_member` for members and invitations.
- `account`'s note on API keys names `inference_keys` for a workspace's inference keys, and `buckets` names
  `import_asset` among the tools that take a `bucket_id`.
- The server instructions name a machine's fan errors among the text from hosts.
- `workspaces` with a workspace adds `invites` (the invitations of the last 24 hours: `invite_id`, `email`, `role`,
  `seen`, `accepted`; `invites_note` when they can't be read) and an `email` on every member, the value
  `remove_member` takes.
- `billing_history` has two more kinds, both with `workspace`: `"workspace"` lists the workspace's charges per day
  (pod, storage, serverless, task, asset, `total`) newest first with a `summary` (billing owner, hourly price, 7-day
  daily average, this month's shared-model spend and sharing credits), and `"shared_earnings"` lists what sharing a
  serving's idle capacity earned, per settlement and per model (`models`).
- `account` takes `include_referral` (the referral link, sign-ups, earnings and the reward `rule`; the first look
  creates the account's referral code) and `include_email_preferences` (whether product update mail is on; it is
  changed in the console). A server without them answers that section with null and a note.
- `asset_files` with an asset linked from a bucket folder (assets `reference.mode` "prefix") lists the bucket
  objects under it one folder level at a time (`prefix` = a folder inside the asset; items `key`, `path`,
  `size_bytes`, `last_modified`, `ext`; `folders`; an opaque cursor). `paths`, `media_kind` and `file_type` are
  refused there. A folder whose bucket connection was removed fails with `credential_not_found` (the user adds the
  connection again in the console), and its cursor passed with another asset with `invalid_argument`.
- `import_asset` takes `source="bucket:<bucket_id>/<folder>"`: without `paths` the folder is linked as one asset that
  can be browsed and copied from but can't be a pod's or task's `input_assets` itself; with `paths` (object keys from
  `buckets`, up to 500) and `name`, just those files, as an asset that can. Nothing is copied and it needs no `confirm`. New errors: `bucket_objects_not_found`,
  `bucket_prefix_empty`.
- `import_asset` with `source` an `"asset_..."` linked from a bucket folder copies the files `paths` names (`path`
  values from `asset_files`, taken exactly whatever characters they hold, or globs when an entry has `*` or `?`;
  brackets are literal; none = all) into a new asset in Meshive storage. This is the one case of
  `import_asset` that takes `confirm`: the preview shows the file count, size, sample paths and the estimated monthly
  storage cost (`estimated_monthly_cost` with its `_display`); a selection that can't be copied (also over the
  200 GiB per copy and 80 GiB per file limits) fails with `subset_not_fetchable`. Exact paths in a folder with more
  files than the preview can read fail with `bucket_objects_unchecked` (not "not found"); the console's file picker
  copies those. The copy runs in the background.
- `source_credentials` takes `kind` and `credential_id`: what uses one credential (the assets linked with a token or
  key and how many pods use each, or the custom templates of a registry login and its active pods and tasks).
- `models` takes `source="shared"`: the shared catalog of models other workspaces opened up, billed per million
  tokens (`price_per_1m_input_tokens`, `price_per_1m_output_tokens`, with a 4-decimal `_display`), with `base_url`
  and each model's `model` name (`shared/<api_model_id>`) to call it with an inference key.
- The server instructions name the inference key tools among the tools that return a secret and the exception to
  `operation_status`, `save_webhook` among the tools whose `confirm` applies to some calls only, and webhook request
  bodies among the text that can come from other people. Some of their sentences are shorter, to stay inside the
  4096 characters clients keep.

- `assets` takes `collection` (true = folder assets, false = single files) and `include_catalog`. Assets that a
  model set or catalog import added are hidden by default; the first page counts them in `catalog_hidden` (0 with
  `include_catalog=true`, which lists them), with a note on how to list them. List rows gain `from_catalog`, `pickle_flag`, `has_unverified_format`, `weight_formats`,
  `has_root_config` and a compact `source`. List rows and a single asset show the connected bucket an asset in the
  user's bucket reads through: `bucket_id`, `bucket_label` and `bucket_status` ("ok", or "removed" once that
  connection was removed); a folder linked from a bucket also names it in `reference`.
- A single asset (`assets` with `asset`) shows where it came from (`source`: Hugging Face repo, revision and commit,
  a CivitAI or direct URL without its query string, the pod and folder it was saved from, or the asset it was copied
  from), `reference` for an asset that points at its source, `child_type_summary`, `weight_formats`,
  `has_root_config`, `active_upload`, and each file's `ext`, `file_type`, `media_kind`, `detected_format`,
  `pickle_flag` and `format_unverified`. A note asks the agent to tell the user before loading pickle files.
- **A single asset lists at most its first 200 files**, by path, with `files_total` and `files_truncated`. Before
  this release every file was returned.
- `delete_workspace` and the `workspace_not_empty` error name `delete_asset` for the workspace's assets.
- `tasks` with `task` shows how the task was submitted: `template_id`, `gpu_vram_gb`, `cpu_preset`,
  `max_duration_seconds`, `webhook_url`, `args`, `env` (values that aren't secret only; `secret_env_keys` names the
  secret ones, whose values are never returned), `input_assets` with `paths`/`strip_prefix`/`is_project`, `project`
  and `output_bucket_id` (null = Meshive storage), and `script_bytes`/`requirements_bytes`. The hourly price is split
  into `compute_rate_per_hour`, `storage_rate_per_hour` and `total_rate_per_hour` (with `_display`), next to
  `task_storage_gb`, `disk_billed_separately`, `refunded_amount`, `fault_class`, `failure_stage` ("fetch" or "run"),
  the input download times and progress, `log_retention_days`, `live_metrics` and `log_containers`. New arguments:
  `include_code` adds the full `script` and `requirements` with a note that scripts can hold secrets (requirements are
  left out, with `requirements_truncated`, when both together pass 400 KiB), and `include_metrics` adds live CPU, RAM
  and GPU use while the task runs on a Meshive machine. List items gain only `template_id`, `gpu_vram_gb`,
  `cpu_preset`, `max_duration_seconds`, `fault_class`, `failure_stage`, `live_metrics` and `refunded_amount`. A task's
  script, requirements and secret env values are left out of every other response that carries a task.
- `logs` reads a task's input download with `container="fetch"` (`"run"` is the script) and a serving's replicas
  with `serving` and `replica`: by default the first running replica whose log it can read, or the replica of a
  failed deployment or of a paused serving, whose last run is in `previous`. New errors `replica_not_found` and
  `replica_logs_unavailable` (both with the replicas and whether each has a log to read) and
  `replica_logs_expired`. A replica without a pod, whose log is collected another way, is read too (`container`
  and `wait` don't apply to it); on a server without that, its error says so instead of telling the agent to wait.
- `estimate_task` and `submit_task` take `project` (`asset`, `entrypoint`, `requirements_path`: run an uploaded
  folder instead of `script`; pass exactly one of them), `registry_login_id` (a private `image`; refused together
  with `template_id`), `output_bucket` (a `bucket_id` from `buckets`, or `"managed"` for Meshive storage; omitted,
  the workspace's default) and `paths`/`strip_prefix` in `input_assets` items. Other `input_assets` keys are refused
  with `invalid_argument`. An `env` value `"***"` (a secret the API hid) is refused with `masked_secret_value`. The
  preview echoes `image_source`, `output_bucket`, `project` and the input assets' file selections. `script` is no
  longer a required argument.
- An `invalid_argument` error from a write tool no longer tells the agent to retry with the same arguments: nothing
  was run, and the fix is a different argument.
- `servings` items gain `registration_id`, `model_retiring`, `is_official`, `endpoint_type`, `modality`,
  `input_modalities`, `output_bucket_id`/`output_bucket_label`, `share_idle_capacity`, `sharing_state`,
  `shared_earned_this_month`, `scale_up_blocked` with its reason and desired count, `cap_migration`, `has_failure`,
  `oom_kind`, `failed_replica`, `stopped_replicas`, `replicas` (status, stage, price, GPU, download progress) and
  `metrics`. One serving adds `failure` and each replica's `failure` and live numbers, with a note that failure text
  can contain the program's output; the scale, pause and delete previews carry no failure text.
- `models` items gain `modality`, `input_modalities`, `endpoint_type`, `is_official`, `takes_image`,
  `can_share_idle_capacity` and the model's recommended context and size details.
- `workspaces` with `workspace` adds `maintenance` (one entry per host maintenance window, with the pods and
  volumes it touches) and `host_threads` (the conversations with the hosts of machines the workspace uses, with
  message and unread counts; message text stays in `host_messages`).
- `machines` items gain `listed`, `price` (per GPU per hour, or per GiB-month on a storage machine; null with a note
  on a CPU machine), `earning_daily`, `pending_payout`, a `summary` of CPU, RAM and rentable disk in GiB, and `setup`
  while a machine is being set up or a step failed. One machine adds `ip`, `gpu_supported`, the full `setup` with its
  log and `specs` (disks in GiB with speeds in MB/s, temperatures and life left; internet speeds in Mbps); its
  `metrics` add disk temperatures and the network interface.
- **`account` always reads the account's API key list** to show `current_key`, the key in use (null, with a note,
  from a server that doesn't say). `include_api_keys` lists every active key with `expired`, `expires_in_days` and
  `is_current`.
- `storages` items gain `usage_warning`, `usage_warning_threshold`, `maintenance_start`/`maintenance_end`,
  `upcoming_maintenance`, `location`, `downloader_state` and `downloader_restarts`, with a note when a host wrote
  something in a maintenance window.
- `templates` list items are a summary with `port_count`, `env_count` and `has_registry_login`; one template adds its
  `envs` (secret values are never shown; `value_set` says one is stored), `ports` with `locked`, `volume_mounts`,
  `semantic_paths`, `command`, `command_argv`, `args`, `volume_required` and `registry_login`.
- The server instructions name serving failures, host maintenance reasons, a machine's setup log and task scripts
  and env as text from others, and task scripts with `include_code` as possibly holding secrets.
- `assets` takes `pod` (a pod_name or display name: the assets that pod uploaded from its watched folders; a deleted
  pod by its pod_name only). An API server that doesn't apply the filter yet is answered with `filter_not_supported`
  instead of the unfiltered list. With `asset` it takes `include_comfy_layout`, which adds `comfy_layout` (the asset's folders and the ComfyUI model role each
  fits). A single asset cut to its first 200 files points to `asset_files` for the rest.
- `download_links` takes `file_ids` (up to 500, from any assets of one `workspace`) and answers with each file's
  `file_id`, `asset_id`, `asset_name` and link, plus `skipped_file_count`. The daily export allowance of accounts
  without a completed payment now fails with `export_limit_reached` (wait until 00:00 UTC) instead of `rate_limited`.
- `upload_asset` takes `asset`: the files are added to that collection in Meshive storage instead of making a new
  asset. Its `upload_id` (starting `add_`) goes to `finish_upload` as before. Adding never replaces a file
  (`file_exists` lists the paths that are already there); files over 200 MiB are refused with
  `file_too_large_for_mcp` and point to the console or the Python SDK. New errors `not_a_collection`,
  `asset_not_managed`, `asset_moving` and `upload_already_completed`.
- `model_sets` works without `template_id`: it lists every model set of the catalog, and with `entries=true` the
  catalog's single files (paged, narrowed by `category`).
- `import_asset` takes `source="catalog:<slug>"` (a catalog entry) and `"model_set:<slug>"` (every file of a set).
  The answer lists each `asset_id` with its `default_role` under `imported` and the entries that couldn't be linked
  under `failed`; calling again retries only those.
- **`source_credentials` answers a viewer too.** It lists `registry_logins` (`registry_login_id`, `server`,
  `username`, never the password). For a member who may not see Hugging Face tokens and CivitAI keys, those two lists
  are `null` with `hf_tokens_note`; before this release the whole tool failed with `forbidden`.
- `create_pod` and `estimate_pod` say that `harvest_destination.credential_id` takes a `bucket_id` from `buckets`.
- `pods` with one `pod` takes `include_assets`, which adds `assets`: the pod's input assets (`connection_id`,
  `origin` deploy or injection, `status`, size and file counts, `include_paths`/`strip_prefix`, `failure_cause` and
  `failure_reason`, the source's text), `fetch_progress` (null when the pod hasn't reported, never 0%),
  `input_slots`, whether it `receives_assets_while_running` or `receives_assets_on_start`, and its asset `volumes`
  with their hourly price and `_display`. A pod that has no row yet answers `assets: null` with `assets_note`; on a
  list the argument is ignored with a `note`.
- `update_pod` takes `add_input_assets` (create_pod's `input_assets` format) and `remove_input_assets`
  (connection_ids of active input assets), which change the pod's input assets with a restart; the preview says the
  input volume is sized for the new set. New errors `input_asset_not_found` and `asset_config_conflict`. Its
  description no longer says that input assets are always kept, and the details of locking newly exposed ports moved
  into the `lock_public_ports` argument.
- `detect_model` takes `asset` (an Asset Hub model) instead of `huggingface_repo`: the answer has `ready` (false while
  it is still uploading) and the repo answer's names (`architecture`, `file_size_bytes`, `weight_formats`,
  `has_config`, `status`, `engine`, `output`, `fit`). The repo answer gains `engine`, `weight_formats`, `has_config`
  and `fit` too.
- The server instructions say which tools add or remove an asset in a pod with or without a restart.
- **`send_host_message` writes to a host from a workspace too**: `workspace` with `machine` (from the workspaces
  tool's `host_threads` or `maintenance`) or `pod`, or `pod` alone. `machine` and `to` are no longer required
  arguments, and `title` comes first. The preview names the workspace and what it runs on that machine (`about`) and
  says when the workspace has no conversation or maintenance with it (`known_thread` false). A confirmed call needs
  the workspace id, not its label. New errors `host_not_reachable` and `pod_not_placed`.
- `host_messages` takes `workspace`: the messages between that workspace and the hosts of the machines it uses
  (`direction` "in" from the host), with `about` and `pods`. `mark_host_messages_read` takes `workspace` instead of
  `machine` for them; `machine` is no longer a required argument.
- **`host_messages` rows no longer carry `related_pods` and `related_pvs`** in host mode: the server attaches every
  pod and volume the workspace has had on the machine to each message, so on a busy machine even a page of five
  passed the response limit. Rows in both modes name at most 5 of them (`about` display names, `pods`) and count all
  of them (`pod_count`, `volume_count`); the `workspaces` detail's `host_threads` and the `send_host_message` preview
  name at most 5 too.
- `account` adds `platform_notices` (incidents and maintenance the Meshive team announced, with the services they
  affect and `user_guidance`) and `platform_incident_active`, only while there are any. The `server_error` and
  `temporarily_unavailable` next_step points to them.
- `transactions` lists storage operations too (a volume being created, grown or deleted, with `capacity` in MiB and
  `storage_type`): every item has `kind` "pod" or "storage", newest first. A `transaction_id` lookup tries a pod
  operation, then a storage one. A server without storage operations adds `storage_operations_unavailable`.
  `create_storage` and `update_storage` say to poll it with their transaction_id.
- `templates` takes `image` (with `registry_login_id` and `platform`): it reads what the image declares
  (`image_config`: env, entrypoint, cmd, exposed ports, volumes, working directory) instead of listing templates.
  New errors `image_not_found`, `registry_credential_required`, `registry_mismatch` and
  `registry_credential_unusable`; a registry's own rate limit is `rate_limited`.
- `machines` with one `machine` adds `network_status` (interfaces with link speed, duplex and carrier, the netplan
  setup and recent automatic network fixes, whose `detail` is machine text) and `disk_health` (each disk's state,
  `idle_write_ms`, the system disk's `root_usage_percent`, the thresholds and `recovering` stalls). `disk_warnings`
  rows gain `gone`.
- `delete_workspace` and the `workspace_not_empty` error name `delete_template` for custom templates.
- The server instructions name host messages as text from renters or hosts, and say that an image no template
  offers needs a custom template.
- `scale_serving` takes `output_bucket` (a `bucket_id`, or `"managed"`), which needs no `confirm`, and
  `share_idle_capacity`. Turning sharing on needs `confirm` and `sharing_consent=true`: the preview lists the terms
  the console's consent dialog shows (`sharing.consent`) and whether replicas restart; a confirmed call without the
  consent fails with `sharing_consent_required`. Turning it off applies at once. New errors
  `sharing_not_available`, `output_bucket_not_found`, `output_bucket_not_verified`, `serving_not_changeable` and
  `not_serving_owner` (only the member who deployed a serving can change it).
- **`deploy_serving` with `share_idle_capacity=true` needs `sharing_consent=true`** after the user agreed to the
  terms its preview lists; before this release the flag alone turned sharing on. It also takes `output_bucket`
  (echoed with its label in the preview; an unknown id is `invalid_argument`). The preview adds `availability`:
  whether the model can be deployed, how many GPUs that fit it are free at or under the cap (`gpus_within_cap`), the
  cheapest of them and the suggested cap, with `_display`. With none, the question says replicas wait for one. A
  failed check leaves `availability` null with `availability_error`.
- `models` takes `source="official"` (Meshive's official catalog, no workspace) and `registration_id` (one model of
  the workspace or the catalog with its GPU `availability`: `status`, `deployable`, `required_vram_gb`,
  `required_host_ram_gib`, `cheapest_gpu`, `price_low`/`price_high`, `suggested_cap_per_hour` and `gpu_candidates`,
  with `_display`; `max_context_tokens` sizes it). A member who may not see availability gets `availability: null`
  with `availability_error`. An id in neither list is `model_not_found`. Lists are paged with `limit` and `cursor`
  and carry `source`.
- **`register_model` lets Hugging Face say what a model is**: without `framework` the server now works it out from
  the repo, as the console does, so a diffusion repo is refused and a repo that doesn't say what it takes fails with
  `modality_required`. The new `takes_image` argument says whether the model takes image input.
- `gpus` takes `rental_type="task"`: the GPUs a task can get now (`price_per_gpu_hour`, `max_gpus_per_task`,
  `vcpu_per_gpu`, `ram_gb_per_gpu`). It needs an API key (`no_api_key` without one).
- The first page of `tasks` adds `counts` (tasks per status and the total). Its description says how to re-run a
  task with its project, file selections and output bucket.
- `delete_workspace` and the `workspace_not_empty` error name `delete_tasks` for finished tasks.
- The server instructions name pods' asset `failure_reason`, machines' network events, templates' `image_config` and
  bucket object keys as text from others, and name turning sharing on as needing `confirm` in `scale_serving`. A
  server test checks that every tool whose `confirm` applies only to some calls is named there.
- `create_access_key` takes `expires_in_days` 30, 90 (default) or 365 and refuses 0 before anything is sent: the API
  no longer makes a key that never expires for this server, only the web console does. `roll_access_key` says such a
  key is rolled in the console, and `deploy_serving` says that with autoscale off a new serving starts at most 10
  replicas.

### Fixed

- **Lowering a serving's price cap is described as it works.** The `scale_serving` description said that lowering
  the cap applies immediately and that replicas above the new setting are removed, which read as if replicas above
  the cap were stopped or moved. A lower cap only applies to replicas started afterwards: running replicas keep the
  GPU and the hourly rate they started with, so the cost can stay above the new cap. The answer to a call that
  lowers the cap now says so, and the description says that only a smaller replica range or turning autoscale off
  removes running replicas.
- **Retry advice only where an outcome is open.** The "reuse this operation_id and the same arguments" advice was
  added to every write tool's error, also where nothing was sent (a preview, a local check, a missing
  `operation_id`) or where the server refused the write for certain (a 4xx, after which the operation_id is
  released), so it contradicted "fix the arguments". It is now added only when a write was sent and its outcome is
  open (a timeout, a 5xx, a 429, an operation still pending). An `operation_id` already used for a request with
  other arguments (`Idempotency-Key Reused`) is `operation_id_reused`, on every write tool including the template
  tools (before: `invalid_request` or `invalid_argument`), and its `next_step` says to look the earlier operation up
  with `operation_status` first. A write the server keeps no operation record of (`run_command`, `ssh_access`,
  `connect_storage`, the upload steps and the like) no longer points at `operation_status` after a timeout or 5xx.
- A confirmed create that no machine can take any more ("No available cluster") is `no_capacity`, not
  `invalid_request`; `download_links` on a linked asset is `linked_asset_not_downloadable`, and on an asset linked
  from a bucket folder `reference_asset_not_downloadable` (read its objects from the bucket).
- `operation_outcome_unknown` (an earlier call with the operation_id still pending or unclear) has its own message
  and `next_step` for every write tool: the server's words named a task or transaction and a "key", which most
  writes don't have. The server's internal `operationRecordId` is no longer passed on.
- `create_storage` refuses a `size_gb` below 10 before sending anything, naming `size_gb` (before: the server's
  `sizeGb` text as `invalid_request`).
- `delete_template` and `save_template` on an official template answer `official_template` (also on confirm, where
  the server answers like a missing id); `templates(template=<custom id>)` without `workspace` says to pass it.
- `export_asset` to Hugging Face checks `hf_token_id` against the workspace's saved tokens in the preview.
- `asset_files` kind views carry `source_pod_name`, which the `pod` filter takes back (a deleted pod's display name
  doesn't find it). A `pod` that finds no pod, in `assets` and `asset_files`, says in its `not_found` next_step to
  pass a deleted pod's pod_name from its rows (`source.pod_name`, `source_pod_name`).
- `deploy_serving` takes `output_bucket="managed"` like `scale_serving` and the task tools; the `deploy_serving` and
  `scale_serving` previews refuse turning sharing on for a model that can't share idle capacity
  (`sharing_not_available`) instead of asking for consent, looking the model up in the workspace's registrations and
  in the official catalog.
- `detect_model(asset=...)` answers `status: "unsupported"` with a `detail` for an asset with no model weights.
- `update_pod remove_input_assets` says that an asset added while the pod ran may leave its files in the pod until
  it is re-created (the preview adds that `remove_pod_asset` deletes them now, before the edit). Sizes in preview questions are never "0 MiB".
- The `finish_upload` description says that a repeated finish returns the same success; only cancelling a finished
  add of files answers `upload_already_completed`. Delete previews round `monthly_storage_saving` to 6 decimals.
- `delete_webhook` checks on confirm that the endpoint is in `workspace` (the server deletes by id alone);
  `save_webhook` refuses a URL that is only the masked form of the stored one (`masked_url_given`), which would drop
  its hidden query string; versioned Discord webhook URLs (`/api/v10/webhooks/...`) are masked and refused as
  arguments like the plain form.
- `roll_inference_key` refuses an expired key in the preview and maps the server's refusal to
  `inference_key_expired`, pointing at `create_inference_key`.
- `remove_member`: the confirmed refusals "Not a Member" and "Member Not Removable" are `member_not_removable`; a
  viewer is refused before the invitation preview; a replayed invitation cancel names the email from the answer. A
  workspace the caller isn't in reads as `unknown_workspace` on the admin-gated routes.
- `update_account` with an `operation_id` always sends the rename, so a retry after an unclear answer gets the
  server's replay instead of "nothing was changed".
- `machines include_fan` and `set_fan_curve` against an API server without fan curve routes keep the machine detail
  or answer `fan_curve_not_supported`, not `not_found`. The `account` note names the inference key tools.

## v1.10.0

Ports that a pod exposes over HTTPS can be locked, and pods created through this server now get them locked by
default (a template port that its template sets open is the exception). A locked port lets through workspace members
signed in to the console and programs that send one of the port's access keys; every other request gets 401. Built
on the `meshive` Python SDK 1.10, which this release needs. There are 7 new tools; existing tool names are
unchanged, and the pod tools gain one argument.

This release also shows why a pod keeps restarting or failed to be created, lists disk warnings for hosts and the
scratch disks a pod create, edit or move affects, lets you send feedback to the Meshive team, and says when lowering
a serving's replicas stops running ones.

### Changed

- **New public ports are locked by default.** `create_pod`, `estimate_pod` and `update_pod` take
  `lock_public_ports` (default `true`). A new pod's exposed ports are created locked, and so is a port an edit newly
  exposes (a new external port, an internal port set to external). A port that is public already keeps the lock it
  has. Before this release these ports were open to anyone who knew the URL, so a script that calls a new pod's URL
  without a key now gets 401: give it an access key, or ask for the port to be unlocked.
- **A port the template sets open is the one exception, and the user is asked about it.** A template's author can
  set one of its ports to open, and such a port is then created open with plain arguments too (also when an edit
  moves a pod to that template). The preview lists it under `open_by_template`, says that it is open because of the
  template and not because the user asked, names the argument that locks it (`"locked": true` on its
  `template_ports` item) and tells the agent to ask the user which they want.
- **Opening a port is spelled out.** `lock_public_ports=false`, or `"locked": false` on an item of `ports` or
  `template_ports`, leaves a port open. The preview then lists it under `open_ports` and warns that anyone who knows
  the URL can reach the app, and the argument descriptions tell the agent to pass it only when the user explicitly
  asks. Previews and results list `locked_ports` too, with one line on how to connect.
- **A lock the server can't give is never replaced by an open port.** When the platform has locking turned off, or
  the API server predates port locks, the pod tools fail with `endpoint_lock_unavailable` (`reason` `disabled` or
  `unsupported`) and nothing is created or changed. Its `next_step` sends the choice back to the user: wait, keep
  the port internal, or ask for open ports, which the agent then previews first. An edit that only locks ports the
  pod already exposes has no such choice: its refusal says that the ports stay as they are and to try again later.
- **A locked port is shown as one.** Every endpoint in `pods` has `access`: `internal`, `locked` or `unlocked`, with
  `locked` (the lock chosen; `lock_state` says whether it is in effect yet), `lock_decided_at`, `access_key_count`
  and `allow_preflight`. A response with a locked port carries `access_note`, and the
  `pods`, `restart_pod` and `run_command` descriptions and the server instructions say the same: a 401 from a locked
  port (a browser is sent to the console to sign in) is the lock working, not a fault, so the pod is not to be
  restarted, edited or deleted for it. To call the app for its own work the agent uses `run_command` against
  `http://localhost:<port>` inside the pod.
- `update_pod` says that an edit which only changes port locks is applied within seconds without a restart, when
  the server's answer says so (no restart, no transaction). If the server could not change a lock that an edit asked
  for, the error is `port_lock_change_failed` with the `ports`, and the agent is told to check and set those ports
  instead of sending the edit again.
- The server instructions have a short `Locked ports` section inside the first 4096 characters (a 401 from a locked
  port is the lock working), name the access key tools under `Secrets`, `set_port_lock` among the `confirm`
  exceptions (with `set_port_preflight` when turning it off), and `create_access_key` and `roll_access_key` as the
  exception to looking a write up with
  `operation_status`. To make room, the notes on paged lists and encrypted storage relocking moved behind the cut,
  where a longer `Port access` section also sits; each list response and the `connect_storage` tool say the same
  where it applies.

- **A lock choice that is not in effect yet is shown.** A lock or unlock takes a few seconds to reach every route of
  the port. Each endpoint in `pods` has `lock_state` (`locked`, `locking`, `unlocked` or `unlocking`; null from a
  server that doesn't say), and `set_port_lock` answers with `state` and one line of advice: until a locking port's
  `lock_state` is `locked` it can still be reached without a key, and until an unlocking port's is `unlocked`
  requests may still get 401. The `pods` and `set_port_lock` descriptions and the server instructions say so too
  (behind the first 4096 characters).
- **Expired access keys stay in the list for 30 days.** `access_keys` marks each key with `expired`, and
  `roll_access_key` accepts an expired key: its preview says there is no overlap (the old value stopped working when
  it expired) and the new value starts a fresh lifetime. `access_key_not_found` now says that a key that expired more
  than 30 days ago is gone. Needs a Meshive API server that lists expired keys; an older one omits them.

- **`data_loss_warning` holds only what a move deletes.** In `start_pod` and `update_pod` previews it is now the
  move sentence naming the scratch disk (for example "Moving this pod deletes its scratch disk at /workspace and its
  files."), without the consent instruction, which stays in the question. It is empty when nothing is deleted,
  including a `start_pod` without an explicit placement. Tool descriptions say "scratch disk" instead of
  "unpreserved workspace files".

### New

- `set_port_lock` locks or unlocks one exposed port without restarting the pod. Locking needs no `confirm`.
  Unlocking does: the preview says that anyone who knows the URL can then reach the app and that the port's access
  keys are kept.
- `access_keys` lists the access keys of one port, or of every exposed port of a pod, with each port's `access`. A
  port that was made internal while it held keys is listed too, so that those keys can be found and revoked. A key's
  value is never listed, only its first characters.
- `create_access_key` creates a key for a locked port (30, 90 or 365 days, or no expiry) and `roll_access_key`
  replaces a key's value while the old one keeps working for an hour, a day, a week or not at all. Both take
  `confirm`, and both treat the value like an SSH password: it is returned once, as `access_key` in the confirmed
  answer, only when the user asked for it; the agent is told to hand it to that user and never to use it or put it in
  files, commits, commands or other tools. The server keeps no operation record of these calls. Every call issues
  another value and none is resent after a timeout, so a call without a clear answer fails with
  `access_key_outcome_unknown` and tells the agent to read `access_keys` before doing anything else; their previews
  say the same for a call that ends on the agent's side, where the usual rule of reusing the operation ID doesn't
  apply.
- `revoke_access_key` revokes a key after `confirm`; its value stops working within seconds.
- `access_keys` shows when each key was last used (`last_used_at`, null when it hasn't been used). It is updated every
  few minutes, so it can lag a little; the description says so. It helps find keys nobody uses any more.
- `set_port_preflight` lets CORS preflight requests (`OPTIONS`) to a locked port reach the app without a key, for a
  web page on another site that calls the port from a browser; every other request still needs a key, and the app's
  own CORS settings decide which sites may call it. Turning it on takes `confirm`, and the preview says that a key put
  in a web page is visible to everyone who opens that page. Turning it off applies at once. Each endpoint in `pods`
  shows the setting as `allow_preflight`.
- `revoke_browser_sessions` signs out every browser session on a pod's locked ports after `confirm`: workspace
  members who opened them in a browser enter again through the console. Access keys keep working, and connections
  that are already open stay open.
  With `all_pods=true` and `workspace` (and no `pod`) it signs out every pod of the workspace at once; that call
  takes the workspace id when confirmed. A call without `pod` and without `all_pods` is refused.
- New error codes with their own `next_step`: `port_not_public`, `port_not_locked`, `port_not_found`,
  `too_many_access_keys`, `access_key_not_found`.

- **`scale_serving` says when running replicas go away.** Lowering a serving's replica count or `max_replicas`,
  or turning autoscale off, removes the replicas running above the new setting within about 30 seconds, and the
  requests they are handling fail. The answer now carries `replicas_removed` and says how many of the running
  replicas are being removed and how many the serving keeps; the tool description states the rule (autoscale off
  holds `min_replicas`, autoscale on allows up to `max_replicas`). No confirmation step was added.
- **Disk warnings for hosts.** `machines` with a `machine` shows `disk_warnings`: a disk that stopped responding
  (`stall`; new workloads are paused and the machine is unlisted until the host lists it again), writes that are slow
  even when the disk is lightly loaded (`slow`), or an almost-full system disk (`full`), each with its device, since
  when, the measured value and the alert level. The list is filled with any `meshive` SDK in the supported range; it
  is empty when the server doesn't send it yet.
- **Why a pod stopped.** `pods` with a `pod` shows `recent_exits`: the times the pod's main container ended
  abnormally, newest first (up to 5), with `at`, `reason`, `oom_kind` (`ram` when it went over its RAM limit, `vram`
  when the GPU ran out of memory), `exit_code` and `message`. A clean exit is listed only when the pod restarted after it. A pod can show `running` while
  its container keeps crashing and restarting, and the description now says to look here then. A `message` can come
  from the pod (for a GPU out-of-memory error it is a line the program logged), so the instructions list it as
  untrusted content. Only the `pods` tool shows them: list items leave the key out, and so do write previews and a
  pod from an SDK or server without it.
- **Why a pod keeps ending or failed to be created.** With a `meshive` SDK and server that send them:
  - `pods` list items carry `restart_count` and `last_exit` while the server says the last exit matters (in the
    current run within the last 30 minutes, while the status is error, shortly before the system stopped the pod for failing repeatedly, or behind a
    failed creation); other items leave both keys out. A single pod carries `restart_count` and `recent_exits`, whose
    items add `current_run`, and no `last_exit`. Exits add `cause` (a fixed identifier such as `gpu_out_of_memory`)
    and `summary` (the server's sentence); `message` stays what the program printed.
  - A pod whose creation failed shows `creation_failure` (`cause`, `summary`, `output`, `exit_code`, `at`, `ref`)
    alone, in place of `creation_failure_reason`, `last_exit` and `recent_exits`, so the program's line appears once.
  - `logs` adds `previous`, the main container's last run that ended: `ended_at`, `exit_code`, `cause`, `summary`,
    `output` and `text` (null when its output could no longer be read). A note from the server, such as where the
    last run is, now stands in front of the untrusted-output warning instead of being replaced by it.
  - `create_pod` returns the `pod_name` right away from servers that assign it, and its `next_step` says to poll
    `pods` with that `pod_name`: it shows `creating` (with the create `transaction_id`) until the pod runs, and why if
    the creation fails.
  - A pod's display name also finds a pod that is being created or whose creation just failed: when the list has no
    pod by that name, one more lookup by name is made (an SDK without it gives `not_found` as before).
  - `transactions` adds `failure` (same fields) to a failed operation; its `detail` is the same summary.
  - None of these fields, nor `creation_failure_reason`, reach a write preview. The instructions now mark every
    `output` and `message` field as untrusted, and the `pods` description explains the fields in one sentence instead
    of a paragraph.
- **New tool: `send_feedback`.** Sends a bug report, an idea or a complaint to the Meshive team, as the console's
  Send feedback does. With `confirm=false` (default) it returns the exact report and sends nothing; it sends after
  the user agrees, with an `operation_id` like every other write. Its description tells the agent to offer it at
  most once per conversation, when a tool fails unexpectedly or the user says something is broken, confusing or
  missing; to keep secrets, environment values, log output and resource names out of the text; and to promise no
  reward. A `server_error` now ends its `next_step` with that offer, and the instructions repeat the rule for clients
  that keep them whole. New error codes: `feedback_unavailable` (the platform isn't taking reports, or the installed
  `meshive` SDK predates `send_feedback`, which the preview already says) and `feedback_rate_limited`.
- **Scratch disk warnings in pod previews.** The previews of `create_pod`, `estimate_pod`, `update_pod` and
  `start_pod` add a top-level `warnings` list of `{code, message}` (most severe first, at most five) when they apply:
  `deletes_scratch_disk`, `move_deletes_scratch_disk`, `spot_scratch_erased` and `hides_files`. Each message is one
  short sentence to show the user as is. Pods list their `scratch_disks` with a `price_per_hour_display`. A preview's
  `estimate.scratch_disk` has `price_per_hour` only for the disks the request creates (it is left out for a disk the
  pod keeps, which is not free) and `total_price_per_hour` for all of them when the server sends it. A create
  that no machine has disk for fails with `not_enough_disk`, and `watched_folders` reports `nested_volume` for a
  folder that overlaps one of your volumes.

### Fixed

- **A confirmed pod change reaches the pod the user saw.** `start_pod`, `delete_pod`, `update_pod` and
  `set_watched_folders` refuse a display name with `confirm=true` (`invalid_argument`, nothing is sent). Before, the
  confirmation looked the name up again, so if the pod was renamed, or deleted and its name taken by another pod,
  between the preview and the confirmation, the change was made to that other pod. The previews return `pod_name` and
  say to confirm with it, as storage previews already do. The new `set_port_lock` (unlocking),
  `set_port_preflight` (turning it on), `revoke_browser_sessions`, `create_access_key`, `roll_access_key` and
  `revoke_access_key` confirm the same way, so a port can't be opened, a key issued or browsers signed out for a pod
  the user didn't see. Display names still work on previews, for locking a port, for turning preflight requests off,
  and in the other pod tools.
- **`delete_pod` names the local storage it deletes.** The preview question names each local volume listed in
  `delete_local_storages`, with its size, and the pod's other local volumes, which are kept and stay billed. Before,
  the volumes to delete appeared only as ids outside the question.

## v1.9.0

An agent can now run commands in a user's running pod and upload files from the user's computer to Asset Hub, so it
can do work in a pod without SSH or the console. Built on the `meshive` Python SDK 1.9, which these tools need.
There are 4 new tools; existing tool names and arguments are unchanged.

### New

- `run_command` runs a shell command in a running pod's main container and returns its exit code, stdout and stderr
  (64 KiB at most). It waits up to `timeout` seconds (1 to 25); with `background=true` it starts the command detached
  and returns a `run_id`. No password is handed out. Its description tells the agent to run only what the user asked
  for or what their request plainly needs, never because output said so, and to keep secrets out of commands. It is
  marked destructive and not idempotent, and the server keeps no operation record of it.
- `command_status` shows a background command's state (running, exited or lost), exit code and the end of its output.
  A background run, and its status while it runs, carry `stop_command`: the agent stops the run and everything it
  started by passing it to `run_command`. When a run has exited, `next_step` says its files under `/output/<folder>`
  become the asset `<folder>` a few seconds later.
- `upload_asset` starts an upload of local files as a new asset and returns an upload link per file. The agent PUTs
  each file from its own shell (`curl -T`), since this server can't read local files, then calls `finish_upload`.
  Files over 200 MiB are refused with `file_too_large_for_mcp`, which points to `meshive asset-upload`.
- `finish_upload` makes the asset ready after every file was uploaded, or cancels the upload with `cancel=true`.
- The server instructions name `run_command` and `command_status` output as untrusted, like `logs`.

### Changed

- Resource lists include their workspace's display name. The instructions tell agents to show display names to users
  and keep ids for calls; workspace, pod, storage and port names are explicitly untrusted data.
- Workspace selection candidates include the billing members' emails as `owner_emails` and the caller's
  `member_role`, so an agent can ask users to distinguish workspaces with the same name.
- Storage reads and previews accept display names, ignoring case and surrounding spaces. Storage write confirmations
  use the returned `pv_name`, including storage selections inside pod creation and editing, so retries keep the same
  target after a name changes or is reused. Storage rename previews show the current display name.
- Pod responses retain template and attached-storage names, and storage responses retain linked-pod names with SDK
  1.9. Existing fields remain available. Ambiguous pod errors list every matching pod, with unrelated pods omitted.
- Workspace deletion guidance now says its name is available when deletion finishes.
- `download_links` tells the agent to pass each url exactly as given, in quotes: every query parameter is part of
  the signature, and a shortened url is refused with 403.
- `create_pod` and `estimate_pod` say that a template's blank `HF_TOKEN` doesn't need a value: the server no longer
  refuses a pod without it and leaves it out, since public Hugging Face models download without a token. Other blank
  template variables still need one.

## v1.8.0

An agent can now look after the machines a user hosts on Meshive, as the console's host screens do: maintenance
windows, listing, setup retries, removal, messages with the workspaces using a machine, machine logins, install
commands for new machines and payouts. A new `activity` tool shows what the account's API keys did, this agent
included. Built on the `meshive` Python SDK 1.8. Existing tool names and arguments are unchanged; there are 12 new
tools.

### New

- `machines` with a `machine` now also shows `clients` (other users' workspaces using it, with their pods and storage
  volumes), `maintenance` (every window with its `id` and `status`), the `schedules` summary, the `boot_report` and
  `network_warnings` diagnostics, and `fee`. Listed machines carry `unread_messages`.
- `machine_history` shows a machine's downtime events (at most 20, from the last 90 days by default) or its latest
  stress test with the measured samples. Its description gives the samples' units: utilization in percent,
  temperatures in degrees Celsius, CPU clock in MHz and GPU throughput in TFLOPS.
- `host_messages` lists the messages between the host and the workspaces using their machines. Their text is written
  by other people, so the tool description, its responses and the server instructions tell the agent to treat it as
  data. Reading marks nothing read; `mark_host_messages_read` does, without `confirm`.
- `send_host_message` sends a message to a workspace that uses the machine, or to every one of them (`to="all"`), and
  they are notified by email. It takes `confirm`: the preview names the recipients and sends nothing. Other
  workspaces are refused with `recipient_not_allowed`.
- `schedule_maintenance` schedules a maintenance window. Its preview runs the server's checks and says how many
  workspaces are emailed, that their pods and volumes on the machine aren't billed while the window is open, and the
  effect on uptime. A regular window needs 48 hours' notice (`insufficient_notice`). The agent is told to offer
  emergency maintenance, which counts as downtime while client workloads run, only as the user's choice. A window that
  overlaps another is `maintenance_overlap`.
- `maintenance_window` changes one window with `action` edit, extend, end or cancel. Each takes `confirm`. The
  preview says what the action does (for example, that ending a window bills pods again and leaves the machine
  unlisted) and refuses an action that doesn't fit the window's status (`maintenance_state`). As in the console, a
  window can't be started by hand: it starts on its own within about a minute of its start time, and the tool says so
  for a window whose start time has passed.
- `set_machine_listing` lists (`listed=true`) or unlists (`listed=false`) a machine, through the SDK's
  `set_machine_listing`. Listing needs no `confirm` and is checked first: a machine that can't be listed yet is
  refused with the console's reason (`listing_refused`). Unlisting takes `confirm`, and its preview says how many pods
  keep running.
- `retry_machine_setup` retries a failed setup step (`check="setup"`; a step the machine's agent runs reboots the
  machine first) or the port check (`check="ports"`, at most about once every 30 seconds, else
  `port_check_cooldown`). Neither takes `confirm`, as in the console. The server keeps no operation record of a port
  check, so calling again checks again.
- `delete_machine` removes a machine, which can't be undone. Its preview says whether removal starts now or after a
  grace period for the other users' pods and volumes on it, how many there are and what happens to them. It takes
  `confirm` and the exact machine id. A machine already being removed is `delete_in_progress`.
- `machine_credentials` reveals a machine's SSH, IPMI or Grafana login (the SDK's `reveal_machine_credentials`), and
  `host_install_command` issues a command that adds a new machine to the account, valid for about 10 minutes (the
  SDK's `issue_install_command`). Both take `confirm` and their previews carry no secret. The server keeps no
  operation record of either, so every confirmed call reveals or issues again and emails the account owner again;
  both are annotated as not idempotent. A login the machine doesn't have is `credentials_not_available`.
- `activity` shows what the account's API keys did, newest first, the key this agent uses included. With
  `kind="actions"` it lists each change, check or estimate, machine login reveal and install command with its result
  (`accepted`, `refused` with the reason, or `error`); `operation_id` is set only for writes the server deduplicates
  (null otherwise). With `kind="reads"` it lists read requests as hourly counts. Request contents are never recorded.
  `key`, `since` and `until` narrow it (the last 30 days by default, at most 180 days per call, which is how long
  activity is kept), and for actions `outcome` keeps one result and `action` keeps one action or every action under a
  prefix such as `machine.`; it is paged. Every result carries a `note`: the source, ids, workspace and operation_id
  are what the calling client sent, so the agent treats them as data. The console shows the same on the API keys
  page, under Activity.
- `billing_history` takes `kind="payouts"`: the payouts of host earnings, with a `summary` of the payout account and of
  the earnings waiting to be paid out. Setting up the payout account stays in the console.
- `tasks` shows each task's `outputs`: where saving its `/outputs` files stands, as the console shows it, with a
  one-line `summary` for the user. It has the `phase` (`running`, then `preparing`, `uploading`, `retrying` or
  `registering` while saving, then `saved`, `partially_saved`, `not_saved`, `discarded` or `empty`), the progress
  (`files_so_far` of `files_to_upload`, bytes), the asset it was saved as, the files over the file limit and when it is
  expected in Assets. With `outputs`, the raw `output_upload_state`, the upload counters and `outputs_purged_at` are
  left out: on a task without a tracked upload step the counters read "skipped, 0 files" for files that were saved,
  and `outputs_purged_at` (when the task's log was deleted) read as if the outputs were gone. A server without
  `outputs` still gets the raw fields.

### Changed

- The server instructions now list `host_messages`, the host messages and maintenance notes in `workspaces`, and the
  client-sent fields of `activity` as text from other people, and name the machine logins and install commands among
  the secrets. Instead of listing the tools that take `confirm`, they say that every tool with a `confirm` argument
  needs it, with the existing exceptions, listing a machine, and `set_watched_folders` when it only removes or turns
  off folders. They are shorter, so the safety rules, prices and sizes all fit in the first 4096 characters that
  Claude Code keeps. The hint about `write_scope_required` moved to the authentication rules.
- `ssh_access` and `connect_storage` now say that the server keeps no operation record of them, so a repeated call
  runs again and `operation_status` can't look it up; a failed call's `next_step` says the same instead of asking to
  retry with the same `operation_id`. Other writes keep the operation-record wording.
- `register_model` no longer offers `framework="sglang"`. Text models run on vLLM, and the server refuses sglang with
  `invalid_request` and a message that says so. Leave `framework` out.
- A write whose `operation_id` the server has already answered now says so. The server returns the first request's
  answer and does nothing new; the result used to look like a fresh success. It now carries `"replayed": true`, and
  its `next_step` starts by saying that the server had already done this write for this operation_id (an earlier
  call, or an automatic retry of this one) and that only a new action needs a new operation_id. Other results are
  unchanged. It needs a `meshive` SDK whose write results carry `replayed`; with an older SDK the result looks as
  before.
- `estimate_pod` and `create_pod` describe the format of each argument in that argument's own description (the
  input schema) instead of the tool description. The tool descriptions were longer than the 4096 characters Claude
  Code keeps, so the end of them, including the `operation_id` rules of `create_pod`, was cut off. Every tool
  description now fits. The arguments, their types and their defaults are unchanged.
- `ssh_access` and `connect_storage` are annotated as not idempotent, like `machine_credentials` and
  `host_install_command`: every call (for `connect_storage`, every confirmed call) issues a new one-time SSH
  password.

### Fixed

- A write cut off by the API closing the connection without answering, or by the connection breaking (`ReadError`,
  `WriteError` and the like), now comes with `operation_lookup`, the method and path to pass to `operation_status`
  with its `operation_id`, as a timed-out write already did. Before, the agent had to guess them. The `meshive` SDK
  1.8 attaches them to these errors.
- From a server without `outputs`, a finished task whose files are saved without a separate upload step after the
  run reports `output_upload_state` `"skipped"` (null on older tasks) with 0 upload files, even when it saved files,
  and agents told users nothing was saved. `tasks` now adds an `outputs_note` to such a task's detail, and once to a
  list that has one: check the saved files with `download_links(task=...)` (an empty list means none are kept: none
  were saved, or they were deleted since), and expect the asset in Assets about 30 minutes after the task ends.
- `delete_workspace`'s `task_outputs` blocker gives the current timings: outputs are usually in Assets within
  seconds after the upload finishes, for some runs about 2 minutes after the last file, and in rare cases up to about
  30 minutes after the task ended. Before, it gave 30 minutes as the usual wait. The agent now stops checking a few
  minutes after the task's outputs show as saved, empty or discarded, or, where `tasks` shows no `outputs`, about 30
  minutes after the task ended.
- The `tasks` description lists every status (`scheduling`, `pulling`, `fetching`, `timed_out` and `stopped` were
  missing) and the usual order, and `submit_task`'s next step now reads queued → scheduling → running.

## v1.7.0

Requests are limited in what they can cost the server, tool calls that use the API take much less CPU, and a
rejected API key gets its error code from every tool. Built on the `meshive` Python SDK 1.7. Tool names and
arguments are unchanged.

### Changed

- Requests over 1 MiB are refused with 413 (before: 4 MiB). A 256 KiB task script still fits.
- A body that isn't UTF-8 JSON is refused with 400, and so is a request with more than 8192 JSON values or nested more
  than 32 levels deep.
- A request with `inputResponses` is refused with 400: no tool asks for input.
- A tool call with more than 4096 argument values, counting a list sent as a JSON string, is refused with
  `invalid_argument`.
- 32 requests are handled at once, and 3 requests can be open with a body over 64 KiB or of unstated size. Others get
  503 with `Retry-After`.
- At the default log level, refused tool calls are no longer logged, and the server's own log lines are cut to their
  two ends.
- The HTTP server now runs with the `httptools` parser. A request's head is limited to 16 KiB, as it was before.
- The HTTP server raises its open file limit to the hard limit when it starts. At the common default of 1024, open
  connections could stop it from accepting new ones, health checks included.
- `gpus` without an API key answers from one copy of the public price list shared by all callers, instead of asking
  the API on every call. A call refreshes a copy over a minute old, and a copy up to ten minutes old is used while the
  refresh is out or if it failed. Without such a copy, the call waits for the refresh, and gets
  `temporarily_unavailable` if it fails or if one failed in the last few seconds. A refresh that takes longer than
  the request timeout as a whole counts as failed.
- Tool calls that use the API take much less CPU. The `meshive` SDK 1.7 no longer loads the CA bundle for each
  client, and `sniffio` is now a dependency: without it, the HTTP library looks for it on every request.

### Fixed

- When the workspace was omitted, given by label or `all`, or a pod was given by name, most tools answered a rejected
  API key (expired, revoked or made up) with a bare `Error executing tool <name>` and no code, and the server logged a
  traceback for each call. Those lookups now report errors like the rest of the call: `invalid_api_key`, and likewise
  `rate_limited`, `temporarily_unavailable` or `unknown_workspace`.
- A call cut off by the API closing the connection without answering, as happens while one of its workers restarts,
  came back as a bare `Error executing tool <name>` with a logged traceback. It now gets `temporarily_unavailable`;
  as after a timeout, a write may have been applied, so the next step says to check it before retrying.
- CPU tasks can now take `max_price_per_hour` (the API quotes them). When the price rises above the cap between the
  estimate and placement, `submit_task` now returns `price_changed` with the new `pricePerHourUsd`, and the agent is
  told not to raise the cap without the user's consent. Before, this came back as a generic `conflict`.

### Self-hosting

- Without request buffering, slow uploads reach the server as they arrive, so limit concurrent requests per client at
  the proxy.

## v1.6.0

An agent can now create a workspace for a user who has none or who wants another, rename one, and delete an empty one.
Built on the `meshive` Python SDK 1.6. Tool names and existing arguments are unchanged.

### New

- `create_workspace` creates a workspace. `name` is optional (at most 63 characters, and different from the name of
  each of the user's workspaces); without one a name like `my-workspace-ab12` is generated. Like `create_pod` and
  `create_storage` it takes `confirm`: with `confirm=false` (the default) it only checks the name and creates nothing, and with
  `confirm=true` it creates the workspace. The agent is told to set it only after the user agrees; the server can't
  check that. A workspace costs nothing by itself; the pods, storage and tasks in it are billed as usual. It needs a
  Read & write key. API keys work across the whole account, so the key that created the workspace can use it.
- A new workspace is set up in the background. Its `status` in `workspaces` is `creating` until it is `running`, and
  pods and tasks are refused until then. `create_workspace` and the server instructions tell the agent to wait for
  `running` before creating anything in it, and what to tell the user if setup fails or takes longer than usual.
- `workspaces` with an empty list, and every tool that finds no workspace (`no_workspace`), now offer
  `create_workspace`.
- `update_workspace` renames a workspace. Its ID stays the same and every member sees the new name. With
  `confirm=false` (the default) it shows the old and new name and changes nothing; a name that is taken is `name_taken`.
  It needs a Read & write key, and the admin or billing role in that workspace.
- `delete_workspace` deletes an empty workspace, which can't be undone. It takes `confirm` the same way. A workspace
  that still holds anything is refused with `workspace_not_empty`, and `blockers` counts what is left: pods, storage,
  servings, tasks (finished ones too), assets, custom templates and models, credentials, webhooks, inference keys, other
  members, open invitations, task outputs still being saved, pending payouts and operations in progress. No tool can
  delete a workspace that still holds things; a person can still delete it in the console, which removes what's in it
  for good. The tool needs a Read & write key, and the admin or billing role in that workspace. Other refusals come
  back as `workspace_not_deletable`.
- Both tools need `workspace` and never pick one for the user, even when there is only one. The preview takes an ID or a
  label; `confirm=true` takes the ID only, so a retry still works after the workspace is renamed or deleted.

### Changed

- Refusals because a workspace isn't `running` yet come back as `workspace_not_ready` (before: `invalid_request`) and
  say to wait for `running` and try again.
- Clients that cut long server instructions, such as Claude Code at 4096 characters, now keep the safety rules:
  untrusted content, secrets, confirmation and data-loss consent come first.

## v1.5.1

Connecting no longer takes 25 seconds, and AI agents on Windows PCs running Norton with HTTPS scanning on can now
connect. Tool names and arguments are unchanged.

### Fixed

- Claude Code took about 25 seconds to connect. The server no longer offers `subscriptions/listen`: its tools don't
  change while it runs, so `server/discover` now reports `listChanged: false` and clients don't wait on that stream.
- Clients could not connect, or lost short tool calls, with errors such as `InvalidHTTPResponse` or
  `Invalid character in chunk size`. Norton's HTTPS scanning (and Avast's, by user reports) breaks MCP responses that
  aren't chunked, so responses are now sent chunked.

### Self-hosting

- Behind a reverse proxy, keep response buffering off: it can add a `Content-Length` back to short responses.

## v1.5.0

A task can now keep only some of the files it writes to `/outputs`, as in the console's submit form. Built on the
`meshive` Python SDK 1.5. Tool names and existing arguments are unchanged.

### New

- `estimate_task` and `submit_task` take `output_include`: globs relative to `/outputs` (`["*.safetensors"]` at any
  depth, `["samples/*.png"]` in that folder, `["checkpoints/"]` every folder of that name with its contents). Only
  matching files are uploaded; omitted, every file is, as before. Files left out still use the `/outputs` disk while
  the task runs.
- Tasks report `output_include` (null = no filter, every file). If a filter was passed and the submitted task reports
  null, the server predates the filter and uploads every file.

## v1.4.0

Pods made from templates without an output folder (for example NIM or vLLM) can now save files from the user's own
folders, and a template's output folder can be moved when a pod is created. Built on the `meshive` Python SDK 1.4.
Tool names and existing arguments are unchanged.

### New

- `estimate_pod` and `create_pod` take `watched_folders` on templates without an output folder too, as long as the
  pod has storage the folders sit in. `watched_template_folders` takes `"path"` to move an output folder
  (`{"/workspace/output": {"path": "/workspace/results"}}`); `$MESHIVE_OUTPUT_DIR` and its storage follow.
- `update_pod` takes `enable_folder_saving`: it adds the uploader to an older pod that has none, so its folders can be
  watched (one restart). `watched_folders` reports `can_enable_saving` when that is possible.
- `set_watched_folders` explains how to save another folder instead of a template folder on a running pod (turn the
  template folder off and add the new one).

## v1.3.0

Quick Deploy model sets that are gated on Hugging Face can now be deployed with the user's own Hugging Face token, as
in the console's Quick Deploy panel. Built on the `meshive` Python SDK 1.3. Tool names and existing arguments are
unchanged.

### New

- `estimate_pod` and `create_pod` take `hf_token_id`: for a Quick Deploy template whose model set is gated on Hugging
  Face, the id of a workspace token (from `source_credentials`) whose Hugging Face account accepted the model's
  license. The set's files download with that token. Like `model_set`, a confirmed create with it returns only after
  the files were linked.
- `model_sets` reports `hf_token_required` and `gated_sources` (the page where each repo's license is accepted) per
  set and `hf_gated` per file, and its `next_step` tells the agent where the user accepts the license.
- New error codes with next steps: `hf_token_required`, `hf_license_not_accepted`, `hf_access_not_approved`,
  `hf_token_rejected` and `model_set_needs_token` (a gated set passed as `model_set` on another template).

## v1.2.0

Pods and storage can now be edited the way the console edits them, storage can be opened over SSH, and pods can start
with a model set. Built on the `meshive` Python SDK 1.2. Tool names and existing arguments are unchanged.

### New

- **`update_pod` tool:** change an existing pod like the console's Edit, passing only what changes: name, template,
  rental type, GPU or CPU line and size, variables, ports, start command and storage (attach, detach or create local
  storage). The preview lists the changes, the hourly price before and after and whether the pod restarts. A running
  pod restarts with the new settings; a stopped pod uses them at its next start; a rename alone doesn't restart it.
  The pod type, premiums and image can't change, and template variables and ports can't be removed.
- **Moving a pod for an edit:** when the pod's machine can't fit the change, `update_pod` returns
  `node_migration_required` and changes nothing. Calling again with `allow_node_migration` needs the user's agreement,
  and for a pod with unpreserved workspace files also `allow_data_loss`, the same separate consent as moving a pod
  with `start_pod`.
- **`update_storage` tool:** rename a volume, grow it (it can't shrink) or set its usage warning. The preview shows the
  new size and the hourly price before and after.
- **`connect_storage` tool:** an SSH login to a volume's files, like the console's Connect. Encrypted storage is
  unlocked and locks again by itself after a set time. The one-time password is handled like `ssh_access`: only when
  you ask, only to you, and never kept as a replayable operation record.
- **`model_sets` tool and `model_set` argument:** list the model sets a template recommends and pass one to
  `estimate_pod` and `create_pod`. The estimate shows the set's file count, size and minimum GPU memory. Creating
  with a set fetches its files first and can take several minutes; if a file can't be added, no pod is created and the
  files already added are reused next time.
- **Clear errors for edits and model sets:** each refusal comes with a code and a next step, for example
  `nothing_to_change`, `pod_type_locked`, `template_env_not_removable`, `storage_not_attached`,
  `local_storage_on_another_machine`, `cannot_change_resources`, `harvest_roots_orphaned` (with the watched folders
  to confirm), `storage_cannot_shrink`, `model_set_unavailable` (with the files that failed) and
  `model_set_not_for_template` (with the sets that fit).
- **Watched folders and input assets as on the console's create screen:** `estimate_pod` and `create_pod` take
  `watched_template_folders` to turn off the template's own watched folders or change their patterns from the start.
  A `watched_folders` entry can be added turned off (`"enabled": false`), and an input asset with `paths` takes
  `"strip_prefix": ""` to keep the chosen files' folder structure.

### Changed

- The instructions every agent receives now cover editing pods and storage, Connect and model sets.
- An `input_assets` entry with a key other than `asset`, `target_dir`, `role`, `paths` and `strip_prefix` is now
  refused instead of silently ignored (which attached the whole asset). Changing the template in `update_pod` lists
  the variables, ports and command that don't carry over in the preview.
- `name_taken` and `local_volume_not_allowed` also say what to do when renaming a pod or a volume, or editing a pod into a spot pod.
- An `input_assets` `paths` entry that matches no file is refused instead of skipped, and a Korean or other accented
  name typed in a different Unicode form (NFC or NFD) than the stored file name now attaches that file.
- `pods` with `show_secrets` says when the login came back as `***`: the server now hides secret values from
  read-only API keys, so the user needs a key with write scope.

## v1.1.0

Pods are now created the way the console creates them, with optional new local storage, a choice of CPU line and the
same checks on sizes and settings. Built on the `meshive` Python SDK 1.1. Tool names and existing arguments are
unchanged.

### New

- **`cpus` tool:** the CPU lines you can rent, with prices per core and per GiB of RAM, and the `cpu_line` key to
  create a pod on one.
- **Local storage with a pod:** `estimate_pod` and `create_pod` take `local_volumes` to create local storage on the
  pod's machine (at least 10 GiB, not for spot pods). The estimate includes its hourly price.
- **CPU line:** `estimate_pod` and `create_pod` take `cpu_line` for CPU pods. Without it the cheapest line that fits
  is used.
- **One operation by ID:** `transactions` takes `transaction_id`, such as the one `create_pod` returns, and shows how
  that operation ended, including failures that have already dropped off the list.
- **Waiting starts:** `start_pod` takes `placement` `wait_same_node` or `wait_any_node` to wait for free capacity
  and start the pod as soon as there is room.
- **Template ports:** `estimate_pod` and `create_pod` take `template_ports` to rename, renumber, expose or hide the
  ports the template opens, like the console's deploy screen. Template ports can't be removed; `ports` opens new ones.
- **Storage usage warning:** `create_storage` takes `usage_warning` and `usage_warning_threshold` (0-1, default 0.9)
  to warn when the volume fills up.

### Changed

- `start_pod` without `placement` lets the server pick what the console's Start button would, instead of always
  `same_node`, and the result's `placement` says which one it used. If that pick would move a pod with unpreserved
  workspace files, the call returns `data_loss_consent_required` with the placement to retry with after consent;
  `allow_data_loss` is only sent together with an explicit `placement`.
- `start_pod` with `wait_any_node` asks for the same separate consent to lose unpreserved workspace files as
  `any_node`, since both can move the pod to another machine.
- Pod settings are checked like the console: vCPU and RAM must be sizes the console offers, ports must not repeat the
  template's, required template variables need values and the start command is limited to 4,096 characters. Errors
  say what to change, with the allowed values where there are some.
- CPU pods default to 8 cores and 32 GiB of RAM, like the console (before: 2 vCPU and 4 GiB).
- `create_storage` needs at least 10 GiB, like the console.
- `volumes` attaches existing network storage only, and `create_storage` creates network storage only. Create local
  storage together with a pod through `local_volumes`.
- `region` (pods and storage) and `disk_type` (storage) are still accepted but ignored.

## v1.0.0

The first stable release of the Meshive MCP server. Claude Code, Codex, Cursor, Gemini CLI and other MCP clients can
manage Meshive GPUs in plain language: look up GPUs and prices, launch and manage pods, run serverless tasks, serve
models, move files through Asset Hub and check spending. From here on the server follows semantic versioning:
tool names and arguments stay compatible within 1.x.

Docker Hub tags from before 1.0.0 (`0.0.1` and the `dev-<sha>` and `real-<sha>` tags built before this release)
are removed on November 12, 2026. Use `1.0.0` or `latest`.

### Tools (39)

- **Account and billing:** `account`, `billing_history`
- **Workspaces:** `workspaces`
- **GPUs and templates:** `gpus` (works without a key), `templates`
- **Pods:** `pods`, `estimate_pod`, `create_pod`, `start_pod`, `stop_pod`, `restart_pod`, `delete_pod`,
  `ssh_access`, `logs`, `transactions`, `watched_folders`, `set_watched_folders`
- **Storage:** `storages`, `create_storage`, `delete_storage`
- **Serving models:** `models`, `detect_model`, `register_model`, `delete_model`, `servings`, `deploy_serving`,
  `scale_serving`, `pause_serving`, `delete_serving`
- **Serverless tasks:** `tasks`, `estimate_task`, `submit_task`, `stop_task`
- **Files (Asset Hub):** `assets`, `import_asset`, `download_links`, `source_credentials`
- **Hosting:** `machines`
- **Recovering a write:** `operation_status`

### How it keeps you in control

- **Confirmation before spending or deleting.** Tools that create, start, delete or raise the cost of something
  return a price or a summary first, and act only when called again with `confirm=true` after you agree.
- **Safe retries.** Every write carries an `operation_id` that becomes an idempotency key, so a retried call is never
  applied twice, and `operation_status` checks what happened to a write whose answer was lost.
- **Read only keys stay read-only.** Write tools need a **Read & write** key; with a **Read only** key the agent can
  look but not change anything.
- **Secrets go only to you.** Pod logins and SSH passwords are hidden unless the agent asks for one pod's login, and
  the agent is told to hand them only to you.
- **Untrusted text stays data.** Logs and other text from containers are marked as data, so the agent doesn't follow
  instructions printed inside your pods.
- **Amounts as the console shows them.** Money fields come with a `*_display` string rounded the way the console
  rounds it, and sizes use the console's units (GiB, MiB; GPU memory in GB).
- **Clear errors.** Every error has a `code`, a `message` and a `next_step` the agent can follow, such as waiting out
  a rate limit or asking you to top up credit.

### Running it

- Hosted at `https://mcp.meshive.ai/mcp` with your API key in the `Authorization` header. The server is stateless and
  stores nothing.
- Self-hosted with `docker run -p 8080:8080 meshive/meshive-mcp:1.0.0` (amd64 and arm64), or from source with
  `pip install .`. Built on the `meshive` Python SDK 1.x.
