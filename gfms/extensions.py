from gfms import analytics, gamification
from gfms.options import OptionInputs, price_options


def register_extensions(app, engine, market, settings, user_dependency):
    @app.get("/api/analytics", tags=["Analytics"])
    def get_analytics(user_id: str = user_dependency):
        return analytics.analytics(engine, settings, user_id)

    @app.post("/api/analytics/snapshots", tags=["Analytics"])
    def save_snapshot(user_id: str = user_dependency):
        return analytics.capture(engine, market, settings, user_id)

    @app.post("/api/options/calculate", tags=["Analytics"])
    def calculate(request: OptionInputs, user_id: str = user_dependency):
        return price_options(request)

    @app.get("/api/challenges", tags=["Gamification"])
    def challenges(user_id: str = user_dependency):
        return gamification.summary(engine, settings, user_id)

    @app.post("/api/challenges/evaluate", tags=["Gamification"])
    def evaluate(user_id: str = user_dependency):
        return gamification.evaluate(engine, settings, user_id)

    @app.get("/api/leaderboard", tags=["Gamification"])
    def leaderboard(user_id: str = user_dependency):
        return gamification.leaderboard(engine, settings, user_id)

    @app.post("/api/leaderboard/join", tags=["Gamification"])
    def join(user_id: str = user_dependency):
        return gamification.join(engine, user_id)

    @app.delete("/api/leaderboard/join", tags=["Gamification"])
    def leave(user_id: str = user_dependency):
        return gamification.leave(engine, user_id)
