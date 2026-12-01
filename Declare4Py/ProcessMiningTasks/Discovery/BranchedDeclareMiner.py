from __future__ import annotations

from collections import defaultdict
from typing import Dict, Iterable, Optional, Set, Tuple

from tqdm.auto import tqdm

from Declare4Py.D4PyEventLog import D4PyEventLog
from Declare4Py.ProcessMiningTasks.AbstractDiscovery import AbstractDiscovery
from Declare4Py.ProcessModels.BranchedDeclareModel import BranchedDeclareModel, BranchingPolicy, BranchingSide
from Declare4Py.ProcessModels.DeclareModel import DeclareModelTemplate
from Declare4Py.Utils.Declare.Checkers import ConstraintChecker


class BranchedDeclareMiner(AbstractDiscovery):

    def __init__(self, log: D4PyEventLog, consider_vacuity: bool, min_support: float,
                 templates: Optional[Iterable[DeclareModelTemplate]] = None,
                 activities: Optional[Iterable[str]] = None, max_branches: int = 2, verbose: bool = True):
        """
        Args:
            log: the event log the constraints are discovered from
            consider_vacuity: True means that vacuously satisfied traces are considered as satisfied
            min_support: the minimum fraction of traces(T/L) a branched constraint must be satisfied in
            templates: the binary templates to mine, by default all positive, non-shortcut binary templates
            activities: the activities to combine, by default all the activities in the log
            max_branches: the maximum number of targets(or sources) of a branched constraint(β in CB Declare)
            verbose: whether to show a progress bar
        """
        super().__init__(log, BranchedDeclareModel(), min_support)
        self.consider_vacuity = consider_vacuity
        if templates is None:
            templates = [t for t in DeclareModelTemplate.get_binary_not_shortcut_templates() if not t.is_negative]
        self.templates = list(templates)
        if activities is None:
            activities = log.get_event_attribute_values(log.get_concept_name()).keys()
        self.activities = sorted(activities)
        self.max_branches = max_branches
        self.verbose = verbose


    def compute_trace_sets(self, side: BranchingSide = BranchingSide.TARGET) -> Dict:
        """
       Checks every singular binary constraint (template, source, target) on the whole log and groups
        the sets of satisfying traces. With target branching the groups are (template, source) and the
        branched activities are the targets. With source branching the groups are (template, target) and
        the branched activities are the sources. Keeps all pair and constraints even below min support
        because their union might go over support.
        """
        side = BranchingSide(side)
        checker = ConstraintChecker()
        groups= defaultdict(dict)
        pairs = []
        for source in self.activities:
            for target in self.activities:
                if source != target:
                    pairs.append((source, target))

        for template in self.templates:
            for source, target in tqdm(pairs, desc=template.templ_str, disable=not self.verbose):
                constraint = {"template": template, "activities": [source, target], "condition": ("", "", "")}
                traces = checker.satisfying_traces(constraint, self.event_log, self.consider_vacuity)
                if not traces:
                    continue #if no trace satisfies constraint
                if side == BranchingSide.TARGET:
                    groups[(template.name, source)][target] = traces # add to the (template, source) group target pointing to traces
                else:
                    groups[(template.name, target)][source] = traces
                # template.name, not the template, DeclareModelTemplate members all compare equal as dict keys
        return dict(groups)

    @staticmethod
    def find_or_branches_bounded(targets: Dict[str, Set[int]], max_branches: int) -> Tuple[Set[str], Set[int]]:
        """
        Greedy top down OR branching algorithm. Starts from all the branched activities (targets or sources)
        and repeatedly removes the one with the smallest contribution(the number of traces covered by
       only that activity) until at most max_branches activities are left.Ties are broken by keeping the
        alphabetical order of activities.

        Args:
            targets: the branched activities of one group, each mapped to the set of traces satisfying
                its singular constraint
            max_branches: the maximum number of activities in the branched side

        Returns:
            the chosen activities and the set of traces covered by their union.
        """
        current = dict(targets)
        coverage = set().union(*current.values()) #union of all traces covered by the activities
        while len(current) > max_branches:
            contributions = {} #dictionary to save targets contribution

            for target in current:
                traces_from_other = set()

                for other_act in current:
                    if other_act != target:
                        traces_from_other.update(current[other_act])

                contributions[target] = len(coverage - traces_from_other)

            min_target = min(contributions, key = contributions.get)
            del current[min_target] #greedy deletion

            coverage = set().union(*current.values())

        return set(current), coverage

    def run(self, policy: BranchingPolicy = BranchingPolicy.OR, side: BranchingSide =BranchingSide.TARGET) -> BranchedDeclareModel:
        """
        Discovers target and source-branched constraints. For now only the OR policy is implemented.

        Returns:
            a BranchedDeclareModel with the discovered constraints and their support.
        """
        policy = BranchingPolicy(policy)
        side = BranchingSide(side)
        if policy != BranchingPolicy.OR:
            raise NotImplementedError("Policy not implemented yet")
        n = self.event_log.get_length()
        min_traces = self.min_support * n

        model = BranchedDeclareModel()

        used_activities = set() #activities present in found constraints
        for (template_name, fixed), branches in self.compute_trace_sets(side).items():
            branch, traces = self.find_or_branches_bounded(branches, self.max_branches) #finds activities and covered traces
            if len(traces) >= min_traces:
                branch = sorted(branch)
                if side == BranchingSide.TARGET:
                    activities = [fixed, branch]
                else:
                    activities = [branch, fixed]
                model.constraints.append({"template": DeclareModelTemplate[template_name],
                                          "activities": activities,
                                          "condition": ("", "", ""),
                                          "branching": {"side": side, "policy": policy},
                                          "support": len(traces) / n,
                                          "traces": traces})
                used_activities.update([fixed, *branch])
        model.activities = sorted(used_activities) #only activities used in the constraints instead of the whole log, can be changed
        model.set_constraints()
        self.process_model = model
        return model