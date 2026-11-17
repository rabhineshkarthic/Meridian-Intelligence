"""Modular, checkpointed market-intelligence workflow.

plan.py          deterministic planner: relevant modules, evidence coverage, tasks and maximum cost (free, local)
tasks.py         contracts for each kind of bounded AI task: instructions, output schema, record and token limits
checks.py        parsing (including recovery of complete records from a cut-off response) and per-record checks
merge.py         combines saved task outputs into one verified analysis, benchmark matrix and completeness checklist
orchestrator.py  runs tasks one at a time with checkpoints, per-task cost ceilings, uncertain-billing handling and resume
"""
