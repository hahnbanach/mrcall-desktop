"""Chat model selection: the CHAT role of the saved model policy."""

import logging
from typing import Optional

logger = logging.getLogger(__name__)


class ModelSelector:
    """The model of a chat turn: an explicit one, else the CHAT role as the
    saved model policy resolves it (`model_policy.resolve_model`), so a chat
    turn obeys the same preset, table and retired-model rules as every other
    call. `model` pins one model for every turn; only tests and isolated
    harnesses pass it — the profile's saved `DEFAULT_MODEL` is never read here.
    """

    def __init__(self, model: Optional[str] = None):
        self.model = model

    def select_model(
        self,
        message: str,
        context: Optional[dict] = None,
        force_model: Optional[str] = None,
    ) -> str:
        if force_model:
            logger.info(f"Using forced model: {force_model}")
            return force_model
        if self.model:
            return self.model
        from zylch.llm.model_policy import resolve_model

        return resolve_model("MODEL_CHAT")
