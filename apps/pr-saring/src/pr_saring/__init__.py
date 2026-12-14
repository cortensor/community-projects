"""PR Saring — an OpenMinion PR review agent (Cortensor Hackathon #5).

Given a public GitHub pull request, the agent fetches the diff, reasons
over it with a real model through the OpenMinion 0.1 Python SDK, and
produces a structured review (verdict + findings + checks). Writing the
report and posting the review comment go through OpenMinion's approval
flow: the report write needs confirmation, posting a comment is a
``dangerous`` tool that always asks a human first.
"""

__version__ = "0.1.0"
