"""CPU lines a CPU pod can run on, with per-core and per-GiB RAM prices. Needs an API key (live stock)."""
from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import Context, MCPServer

from ..client import meshive_client
from ..errors import invalid_argument
from ..serialize import to_dict
from ._common import READ_ONLY, call, meshive_tool
from .gpus import MACHINE_FILTER_DOCS, RENTAL_TYPES, machine_filters


def register(server: MCPServer) -> None:
    @meshive_tool(server, "cpus", title="List CPU Lines", annotations=READ_ONLY, arg_docs={
        "rental_type": '"demand" (default) or "spot", the cheaper preemptible tier.',
        **{k: v for k, v in MACHINE_FILTER_DOCS.items() if k != "min_cuda"},
    })
    async def cpus(ctx: Context[Any, Any], rental_type: str = "demand", region: str | None = None,
                   min_uptime: float | None = None, min_download_mbps: int | None = None,
                   min_upload_mbps: int | None = None) -> dict[str, Any]:
        """Show the CPU lines a CPU pod can run on right now, with hourly USD prices per vCPU core and per GiB of RAM.
        A line is a CPU vendor, product line and generation with a fixed RAM type (`ddr_type`, 0 = unknown). Pass its
        `cpu_line` to estimate_pod or create_pod; without one the cheapest line that fits is used.
        `max_vcpus_per_pod` and `max_ram_per_pod` (MiB) are the most one pod can get on a single machine.
        `machines` lists each machine of the line: what one pod can get there, the host's `region`, `uptime_percent`
        and measured `download_mbps`/`upload_mbps` (null = not known; a filter leaves those machines out). Filter on
        them with `region`, `min_uptime`, `min_download_mbps` and `min_upload_mbps`. The filters narrow the list only:
        create_pod still puts the pod on any machine of the line that fits.
        Use `rental_type` "spot" for the cheaper preemptible tier."""
        rental_type = (rental_type or "demand").lower()
        if rental_type not in RENTAL_TYPES:
            raise invalid_argument("rental_type must be 'demand' or 'spot'.", allowed=list(RENTAL_TYPES))
        machine = machine_filters(region=region, min_uptime=min_uptime, min_download_mbps=min_download_mbps,
                                  min_upload_mbps=min_upload_mbps)
        async with meshive_client(ctx) as client:
            items = await call(client.list_cpus, rental_type=rental_type, **machine)
        rows = [to_dict(line) for line in items]
        return {"items": rows, "total": len(rows)}
