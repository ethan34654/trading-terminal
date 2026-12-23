"""Random forest: the average of many decision trees that each saw other days and other signals."""
from .learning import Learner


class Forest(Learner):
    key, name = "forest", "Random forest"
    about = "Averages 300 decision trees, each built from rules such as \"RSI above 60 and volume falling\" that worked on past days."
    assumes = "Similar signals lead to similar moves. It can't expect a larger move than those it has seen."

    def train(self, x, y, held=None, setting=None):
        from sklearn.ensemble import RandomForestRegressor
        # Neighboring days share most of their outcome, so a leaf with few days would only remember one event. Each tree draws
        # half of the days for the same reason
        forest = RandomForestRegressor(300, min_samples_leaf=max(20, len(x) // 40), max_features=0.4, max_samples=0.5, random_state=1, n_jobs=-1)
        return forest.fit(x, y), None

    def predict(self, trained, x):
        return trained.predict(x)

    def importance(self, trained):
        return trained.feature_importances_


MODELS = [Forest()]
