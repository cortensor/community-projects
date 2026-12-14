from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class OpportunityItem(BaseModel):
    id: str
    title: str
    platform: str = "unknown"
    reward_usd: float = 0.0
    url: str = ""
    deadline: str = ""
    competition: int = 0
    status: str = "open"
    notes: str = ""


class ItemChange(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    title: str
    change_type: str = Field(alias="changeType")
    summary: str
    urgency: str = "normal"


class ShepherdReport(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    memory_recall: str = Field(alias="memoryRecall", description="What the agent remembers from prior runs in this session, or first run.")
    new_items: list[ItemChange] = Field(default_factory=list, alias="newItems")
    changed_items: list[ItemChange] = Field(default_factory=list, alias="changedItems")
    top_opportunity_id: str = Field(default="", alias="topOpportunityId")
    recommended_action: str = Field(alias="recommendedAction")
    human_approval_required: bool = Field(default=True, alias="humanApprovalRequired")
    action_draft: str = Field(default="", alias="actionDraft")
    memory_notes: str = Field(alias="memoryNotes", description="Compact memory the agent should retain for the next run.")
