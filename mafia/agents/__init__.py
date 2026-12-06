"""Agent registry. Add new brains here so tournaments and the GUI can find them."""
from .baselines import HeuristicAgent, RandomAgent
from .bayesian import BayesianAgent
from .csp_agent import CSPAgent
from .evolved import EvolvedAgent
from .hmm import HMMAgent
from .qlearning import QLearningAgent
from .monte_carlo import MonteCarloAgent
from .params import AgentParams
from .supervised import SupervisedAgent
from .supervised_human import SupervisedHumanAgent

AGENTS = {
    "random": RandomAgent,
    "heuristic": HeuristicAgent,
    "bayesian": BayesianAgent,
    "montecarlo": MonteCarloAgent,
    "csp": CSPAgent,
    "hmm": HMMAgent,
    "evolved": EvolvedAgent,
    "qlearning": QLearningAgent,
    "supervised": SupervisedAgent,
    "supervised_human": SupervisedHumanAgent,
}

__all__ = ["AGENTS", "AgentParams", "RandomAgent", "HeuristicAgent",
           "BayesianAgent", "MonteCarloAgent", "CSPAgent", "HMMAgent", "SupervisedAgent", "SupervisedHumanAgent",
           "EvolvedAgent", "QLearningAgent"]
