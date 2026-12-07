"""Archived classifier for historical regression tests; not imported by the bot."""
"""Small regularized logistic classifier, trained from scratch on past bars.
A purged temporal holdout is never included in fitting. This is a baseline,
not evidence of a profitable forecasting edge.
"""
import math

def sigmoid(z):
    return 1 / (1 + math.exp(-max(-30, min(30, z))))

class Classifier:
    horizon = 3  # 15 minutes on the fixed 5m bar interval

    def fit(self, fs):
        rows = [(f['x'], int(fs[i+self.horizon]['price'] > f['price']))
                for i,f in enumerate(fs) if 60 <= i < len(fs)-self.horizon]
        cut = int(len(rows)*.75)
        train, test = rows[:max(0,cut-self.horizon)], rows[cut:]
        if len(train) < 200 or len(test) < 60:
            return None
        self.w = [0.0]*8
        for _ in range(80):
            grad = [0.0]*8
            for x,y in train:
                vec = [1]+x
                err = sigmoid(sum(w*v for w,v in zip(self.w,vec)))-y
                for j,v in enumerate(vec):
                    grad[j] += err*v
            for j in range(8):
                self.w[j] -= .06*(grad[j]/len(train) + (.01*self.w[j] if j else 0))
        probs = [self.predict(x) for x,y in test]
        accuracy = sum((p>=.5)==bool(y) for p,(_,y) in zip(probs,test))/len(test)
        majority = max(sum(y for _,y in test), sum(1-y for _,y in test))/len(test)
        brier = sum((p-y)**2 for p,(_,y) in zip(probs,test))/len(test)
        return dict(accuracy=accuracy, baseline=majority, brier=brier,
                    train_samples=len(train), test_samples=len(test), horizon_bars=self.horizon,
                    weights=self.w, train_end_ts=fs[60+cut-self.horizon-1]['ts'])

    def predict(self, x):
        return sigmoid(sum(w*v for w,v in zip(self.w,[1]+x)))
