"""LSTM: a small neural network that reads the last days in order and keeps a memory of what mattered.

It is written out in numpy. PyTorch would do the same, but is a download of over 100 MB for a network this small.
"""
import numpy as np

from .learning import Learner, signals

UNITS = 12           # size of the memory
MOST_ROUNDS, PATIENCE = 40, 6
BATCH, SPEED, DECAY = 64, 0.004, 0.002
NETWORKS = 3         # they start from different random weights, and their average depends less on that luck


def sigmoid(z):
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


class Network:
    """One LSTM layer, and a weighted sum of its last state. Written for a whole batch of examples at once."""

    def __init__(self, inputs, units, dice):
        self.units = units
        self.gates = dice.normal(0, 1 / np.sqrt(inputs + units), (inputs + units, 4 * units))    # forget, store, show, candidate
        self.bias = np.zeros(4 * units)
        self.bias[:units] = 1.0    # it starts out remembering
        self.out = dice.normal(0, 0.1, units)
        self.out_bias = np.zeros(1)

    @property
    def weights(self):
        return [self.gates, self.bias, self.out, self.out_bias]

    def forward(self, x, keep=None):
        """The prediction for each example of x (examples, days, signals). keep: a list that gets what slopes needs."""
        state = memory = np.zeros((len(x), self.units))
        for day in range(x.shape[1]):
            seen = np.hstack([x[:, day], state])
            raw = seen @ self.gates + self.bias
            forget, store, show = np.split(sigmoid(raw[:, :3 * self.units]), 3, axis=1)
            candidate = np.tanh(raw[:, 3 * self.units:])
            before, memory = memory, forget * memory + store * candidate
            state = show * np.tanh(memory)
            if keep is not None:
                keep.append((seen, forget, store, show, candidate, before, memory))
        self.last = state
        return state @ self.out + self.out_bias

    def slopes(self, x, y):
        """How the average squared error changes with each of the weights, by going back through the days."""
        steps = []
        wrong = 2 * (self.forward(x, steps) - y) / len(x)
        d_gates, d_bias = np.zeros_like(self.gates), np.zeros_like(self.bias)
        d_state, d_memory = np.outer(wrong, self.out), np.zeros((len(x), self.units))
        for seen, forget, store, show, candidate, before, memory in reversed(steps):
            shown = np.tanh(memory)
            d_memory = d_memory + d_state * show * (1 - shown ** 2)
            d_raw = np.hstack([d_memory * before * forget * (1 - forget), d_memory * candidate * store * (1 - store),
                               d_state * shown * show * (1 - show), d_memory * store * (1 - candidate ** 2)])
            d_gates += seen.T @ d_raw
            d_bias += d_raw.sum(axis=0)
            d_state = (d_raw @ self.gates.T)[:, -self.units:]
            d_memory = d_memory * forget
        return [d_gates, d_bias, self.last.T @ wrong, wrong.sum(keepdims=True)]


def learn(network, x, y, dice, rounds, held=None):
    """Trains with Adam. With held, returns the number of rounds that did best on it and leaves the network as it was then."""
    speed, size = [np.zeros_like(w) for w in network.weights], [np.zeros_like(w) for w in network.weights]
    step, best = 0, (np.inf, 0, None)
    for round_ in range(1, rounds + 1):
        for rows in np.array_split(dice.permutation(len(x)), max(1, len(x) // BATCH)):
            step += 1
            slopes = network.slopes(x[rows], y[rows])
            length = np.sqrt(sum((s ** 2).sum() for s in slopes))
            for weight, slope, v, s in zip(network.weights, slopes, speed, size):
                slope = slope / max(1.0, length)    # one odd batch can't throw it off
                v += 0.1 * (slope - v)
                s += 0.001 * (slope ** 2 - s)
                weight -= SPEED * (v / (1 - 0.9 ** step) / (np.sqrt(s / (1 - 0.999 ** step)) + 1e-8) + DECAY * weight)
        if held:
            error = np.mean((network.forward(held[0]) - held[1]) ** 2)
            if error < best[0]:
                best = error, round_, [w.copy() for w in network.weights]
            elif round_ - best[1] >= PATIENCE:
                break
    if held:
        for weight, kept in zip(network.weights, best[2]):
            weight[...] = kept
        return best[1]
    return rounds


class Lstm(Learner):
    key, name = "lstm", "LSTM neural network"
    about = "A small neural network that reads the last 20 days in order and learns which of them to remember."
    assumes = "The order of recent days matters, and the past has enough examples to learn it. Networks often learn noise instead."
    window = 20
    seen = ["1-day return", "1-month return", "RSI", "distance to the 50-day average", "volume", "volatility"]

    def columns(self, past, choice):
        return signals(past.prices)[self.seen]

    def train(self, x, y, held=None, setting=None):
        networks, rounds = [], []
        for seed in range(NETWORKS):
            dice = np.random.default_rng(seed)
            networks.append(Network(x.shape[2], UNITS, dice))
            rounds.append(learn(networks[-1], x, y, dice, setting[seed] if setting else MOST_ROUNDS, held))
        return networks, rounds

    def predict(self, trained, x):
        return np.mean([network.forward(x) for network in trained], axis=0)


MODELS = [Lstm()]
