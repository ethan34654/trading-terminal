"""Gradient boosting with XGBoost: small decision trees built one after another, each correcting the ones before it."""
from .learning import Learner

MOST_TREES, PATIENCE = 300, 30


def load_xgboost():
    # On Windows, XGBoost needs a Microsoft file (vcomp140.dll) that not every computer has. scikit-learn brings its own and
    # loads it, so it has to come first
    import sklearn  # noqa: F401
    try:
        import xgboost
    except ImportError:
        raise
    except Exception:    # its own error type, for a library that doesn't load
        raise ValueError("XGBoost doesn't start on this computer. Installing Microsoft's Visual C++ Redistributable usually fixes that")
    return xgboost


class Boosting(Learner):
    key, name = "xgboost", "XGBoost"
    about = "Builds small decision trees one after another, each correcting the mistakes left by the ones before it."
    assumes = "Similar signals lead to similar moves. It learns fast, so it also picks up patterns that were luck."

    def train(self, x, y, held=None, setting=None):
        xgboost = load_xgboost()
        model = xgboost.XGBRegressor(
            n_estimators=setting or MOST_TREES, early_stopping_rounds=PATIENCE if held else None, learning_rate=0.03, max_depth=3,
            min_child_weight=max(20, len(x) // 40), subsample=0.5, colsample_bytree=0.5, reg_lambda=5, random_state=1, n_jobs=1)
        if held:
            model.fit(x, y, eval_set=[held], verbose=False)
            return model, model.best_iteration + 1
        return model.fit(x, y), setting

    def predict(self, trained, x):
        return trained.predict(x).astype(float)

    def importance(self, trained):
        return trained.feature_importances_


MODELS = [Boosting()]
