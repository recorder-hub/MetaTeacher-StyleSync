import json
import sys
import time
from pathlib import Path


UE_PYTHON = (
    r"D:\software\UE_5.6\Engine\Plugins\Experimental"
    r"\PythonScriptPlugin\Content\Python"
)
sys.path.insert(0, UE_PYTHON)

import remote_execution


TOTAL_CONTROLS = 153
CHUNK_SIZE = 8
UE_SCRIPT = (
    "D:/ue_proj/ccc/Saved/MetaTeacher/scripts/"
    "rebuild_medtalk_control_rig_track.py"
)
CLIENT_REPORT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_chunk_client_report.json"
)


def connect():
    session = remote_execution.RemoteExecution()
    session.start()
    for _ in range(10):
        time.sleep(0.5)
        if session.remote_nodes:
            session.open_command_connection(
                session.remote_nodes[0]["node_id"]
            )
            return session
    session.stop()
    raise RuntimeError("Unreal Editor remote node not found")


def main():
    completed = []
    for start in range(0, TOTAL_CONTROLS, CHUNK_SIZE):
        end = min(start + CHUNK_SIZE, TOTAL_CONTROLS)
        session = connect()
        command = (
            f"exec(open('{UE_SCRIPT}', encoding='utf-8').read()); "
            f"print(key_range({start}, {end}))"
        )
        try:
            result = session.run_command(
                command,
                unattended=True,
                raise_on_failure=True,
            )
        finally:
            session.stop()
        completed.append([start, end])
        print(
            f"Completed controls [{start}, {end}): "
            f"{result.get('output', [])}",
            flush=True,
        )
        CLIENT_REPORT.write_text(
            json.dumps(
                {"completed_ranges": completed},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        time.sleep(0.5)


if __name__ == "__main__":
    main()
