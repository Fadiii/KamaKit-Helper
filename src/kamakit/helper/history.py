"""Read the price history the game shows when the player opens an item's history window in a marketplace."""

from kamakit.economy.history import decode
from kamakit.economy.historyrecords import history_event


class HistoryTracker:
    def feed(self, msg, outgoing):
        if outgoing or msg.name != "price_history":
            return None
        try:
            history = decode(msg.raw_body)
        except (ValueError, KeyError, UnicodeDecodeError):
            return None
        return history_event(history) if history.item_id else None
