"""Interactive chat with the agent: short-term memory, long-term memory and feedback.

    python -m coursedeck.agent.chat [--model haiku]

Commands:
    /good                 rate the last answer +1
    /bad [correction]     rate it -1; a correction is remembered for later sessions
    /remember <text>      remember a preference ("I teach the Fall 2011 run of 12.010")
    /memory               list remembered facts
    /forget <id>          delete a fact
    /quit
"""

import argparse
import sys

from dotenv import load_dotenv

from coursedeck.agent.loop import Agent, console_approver
from coursedeck.agent.mcp_client import McpTools
from coursedeck.agent.memory import Session
from coursedeck.llm.models import MODELS


def handle(session: Session, line: str) -> str:
    cmd, _, arg = line.partition(" ")
    arg = arg.strip()
    if cmd == "/good":
        session.feedback(+1)
        return "Thanks, rating saved."
    if cmd == "/bad":
        rec = session.feedback(-1, arg)
        return (f"Saved; correction remembered as {rec['fact_id']}." if arg else
                "Saved. Add a correction (/bad <what to do instead>) to change later answers.")
    if cmd == "/remember" and arg:
        return f"Remembered as {session.memory.add(arg, 'preference').id}."
    if cmd == "/memory":
        return "\n".join(f"{f.id}  [{f.created[:10]}, {f.kind}] {f.text}"
                         for f in session.memory.facts) or "Nothing remembered."
    if cmd == "/forget" and arg:
        return "Forgotten." if session.memory.forget(arg) else f"No fact {arg}."
    return __doc__.split("Commands:")[1]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--model", default="haiku", choices=list(MODELS))
    args = ap.parse_args()
    load_dotenv()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    with McpTools.stdio() as mcp:
        session = Session(Agent(model=args.model, approver=console_approver, mcp=mcp))
        if session.memory.removed:
            print(f"(expired facts removed: {len(session.memory.removed)})")
        print("CourseDeck agent. /help for commands, /quit to exit.")
        while True:
            try:
                line = input("\n> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if line in {"/quit", "/exit"}:
                break
            if line.startswith("/"):
                try:
                    print(handle(session, line))
                except ValueError as e:
                    print(e)
                continue
            if line:
                res = session.ask(line)
                print(f"\n{res.answer}\n\n[{res.stop_reason}; {res.steps} steps; "
                      f"{[c['tool'] for c in res.tool_calls]}; ${res.cost_usd:.5f}]")


if __name__ == "__main__":
    main()
