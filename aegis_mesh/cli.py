"""Read one task from stdin. Local execution is the default."""

import argparse
import os
import sys
from pydantic import ValidationError

from aegis_mesh.agents.bedrock import Bedrock
from aegis_mesh.core.observability import configure_logging
from aegis_mesh.orchestration.tasks import run_task
from aegis_mesh.schemas.tasks import Input, Task, Halt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bedrock", action="store_true")
    parser.add_argument("--allow-paid", action="store_true")
    args = parser.parse_args()
    configure_logging()
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise Halt("request_too_large")
        gateway = None
        if args.bedrock:
            gateway = Bedrock(
                os.getenv("MESH_MODEL_ID", ""),
                os.getenv("AWS_REGION", ""),
                allow_paid=args.allow_paid,
            )
        task = (Input if gateway else Task).model_validate_json(raw)
        print(run_task(task, gateway=gateway).model_dump_json())
    except ValidationError:
        parser.exit(2, "invalid request\n")
    except Halt as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
