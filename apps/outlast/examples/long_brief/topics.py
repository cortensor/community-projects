"""The twenty topics every measurement run briefs, in this order.

They are fixed so that two runs can be compared: the same topics, the same five turns.
All are questions a small poultry farm really asks, the same farm the Farmhand example
keeps the ledger for.
"""

from __future__ import annotations

TOPICS: tuple[str, ...] = (
    "How many hours of light laying hens need, and what happens when they get fewer",
    "Reducing feed waste in a deep-litter layer house",
    "When to cull a laying hen that has stopped producing",
    "Keeping day-old chicks warm through a power cut",
    "Clean drinking water for a flock of five hundred birds",
    "Biosecurity rules for visitors to a small poultry farm",
    "Spotting Newcastle disease early in a layer flock",
    "Storing eggs without refrigeration in a hot climate",
    "Pricing a crate of eggs when feed costs change every month",
    "Keeping rats out of the feed store",
    "A vaccination calendar for pullets from day one to point of lay",
    "Wet litter: causes and what to do about it",
    "Record keeping for a farm with three pens",
    "Heat stress in laying hens during the dry season",
    "Buying point-of-lay pullets or raising day-old chicks",
    "Feather pecking: why it starts and how to stop it",
    "Mixing feed on the farm or buying it bagged",
    "What to do in the first hour after finding many dead birds",
    "Collecting, grading and packing eggs to cut breakage",
    "Giving up a pen for two weeks: cleaning and resting between flocks",
)
