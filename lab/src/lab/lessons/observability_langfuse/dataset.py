"""BANKING77 test split: loading and label normalisation (spec §2).

Pure except `Banking77Source`.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from lab.lesson_api import DatasetInfo
from lab.ports import DatasetFetcher

HF_REPO = "PolyAI/banking77"
REVISION = "1846984189f2bc0ac51c6fc3a600fa9e1714e0c6"
FILE = "data/test-00000-of-00001.parquet"
SUBSET = "test split, stratified by intent"

# Official class_label names from the HF card (order = integer label 0..76).
LABEL_NAMES: tuple[str, ...] = (
    "activate_my_card",
    "age_limit",
    "apple_pay_or_google_pay",
    "atm_support",
    "automatic_top_up",
    "balance_not_updated_after_bank_transfer",
    "balance_not_updated_after_cheque_or_cash_deposit",
    "beneficiary_not_allowed",
    "cancel_transfer",
    "card_about_to_expire",
    "card_acceptance",
    "card_arrival",
    "card_delivery_estimate",
    "card_linking",
    "card_not_working",
    "card_payment_fee_charged",
    "card_payment_not_recognised",
    "card_payment_wrong_exchange_rate",
    "card_swallowed",
    "cash_withdrawal_charge",
    "cash_withdrawal_not_recognised",
    "change_pin",
    "compromised_card",
    "contactless_not_working",
    "country_support",
    "declined_card_payment",
    "declined_cash_withdrawal",
    "declined_transfer",
    "direct_debit_payment_not_recognised",
    "disposable_card_limits",
    "edit_personal_details",
    "exchange_charge",
    "exchange_rate",
    "exchange_via_app",
    "extra_charge_on_statement",
    "failed_transfer",
    "fiat_currency_support",
    "get_disposable_virtual_card",
    "get_physical_card",
    "getting_spare_card",
    "getting_virtual_card",
    "lost_or_stolen_card",
    "lost_or_stolen_phone",
    "order_physical_card",
    "passcode_forgotten",
    "pending_card_payment",
    "pending_cash_withdrawal",
    "pending_top_up",
    "pending_transfer",
    "pin_blocked",
    "receiving_money",
    "Refund_not_showing_up",
    "request_refund",
    "reverted_card_payment?",
    "supported_cards_and_currencies",
    "terminate_account",
    "top_up_by_bank_transfer_charge",
    "top_up_by_card_charge",
    "top_up_by_cash_or_cheque",
    "top_up_failed",
    "top_up_limits",
    "top_up_reverted",
    "topping_up_by_card",
    "transaction_charged_twice",
    "transfer_fee_charged",
    "transfer_into_account",
    "transfer_not_received_by_recipient",
    "transfer_timing",
    "unable_to_verify_identity",
    "verify_my_identity",
    "verify_source_of_funds",
    "verify_top_up",
    "virtual_card_not_working",
    "visa_or_mastercard",
    "why_verify_identity",
    "wrong_amount_of_cash_received",
    "wrong_exchange_rate_for_cash_withdrawal",
)

assert len(LABEL_NAMES) == 77

INFO = DatasetInfo(
    name="BANKING77 (Casanueva et al., 2020)",
    url=f"https://huggingface.co/datasets/{HF_REPO}",
    license="CC-BY-4.0",
    revision=REVISION,
    subset=SUBSET,
    redistributable=True,
    hf_repo=HF_REPO,
    files=(FILE,),
)


class IntentSample(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    stratum: str  # label name
    text: str
    label: str  # gold intent name (as in LABEL_NAMES)


def normalize_label(raw: str) -> str:
    """Case-insensitive match against LABEL_NAMES; trailing `?` ignored. Unknown stays as-is."""
    key = raw.strip().rstrip("?").casefold()
    for name in LABEL_NAMES:
        if name.rstrip("?").casefold() == key:
            return name
    return raw.strip()


def label_name(index: int) -> str:
    if not 0 <= index < len(LABEL_NAMES):
        raise ValueError(f"label index out of range: {index}")
    return LABEL_NAMES[index]


def parse_rows(rows: Iterable[Mapping[str, Any]], *, id_prefix: str = "test") -> list[IntentSample]:
    """Parquet/JSONL rows → samples. Ids are `{id_prefix}-<row index>` (stable at pinned rev)."""
    samples: list[IntentSample] = []
    for i, row in enumerate(rows):
        text = str(row["text"]).strip()
        raw = row["label"]
        if isinstance(raw, int | float) and not isinstance(raw, bool):
            name = label_name(int(raw))
        else:
            name = normalize_label(str(raw))
        samples.append(IntentSample(id=f"{id_prefix}-{i}", stratum=name, text=text, label=name))
    return samples


def read_parquet(path: Path) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    return list(pq.read_table(path).to_pylist())


def parse_jsonl(text: str) -> list[IntentSample]:
    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    return parse_rows(rows)


class Banking77Source:
    info = INFO

    async def load(self, fetcher: DatasetFetcher) -> Sequence[IntentSample]:
        path = await fetcher.file(INFO, FILE)
        return parse_rows(read_parquet(path))


SOURCE = Banking77Source()
