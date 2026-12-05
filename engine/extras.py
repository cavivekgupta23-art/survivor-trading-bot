"""Stand-ins for the parts of the bot that are not in this public copy.

The private build also works exchange promotions (campaign task cards, volume targets, trading
tournaments) and runs a separate social media worker. Those modules are left out of this
repository. The inert classes below keep the main loop importable, so the engine still runs
in paper mode without them: every call is a no-op.
"""


class _Off:
    status = "not included"
    last_error = None
    p = {}

    def __init__(self, *args, **kwargs):
        pass

    def view(self, *args, **kwargs):
        return {}

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


VolumeRunner = PointsDaily = ButtonSampler = TournamentReviewer = TournamentJoiner = AlphaPlanner = _Off


def analyse_campaign(*args, **kwargs):
    return None


def build_promo_tasks(*args, **kwargs):
    return 0


def add_engine_task(*args, **kwargs):
    return None


def fill_missing_campaigns(*args, **kwargs):
    return None


def expire_tasks(*args, **kwargs):
    return None


def apply_card_fixes(*args, **kwargs):
    return None
