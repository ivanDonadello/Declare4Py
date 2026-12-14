from __future__ import annotations

from collections import defaultdict
from itertools import combinations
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
    def find_or_branches_bounded(branch_traces: Dict[str, Set[int]], max_branches: int) -> Tuple[Set[str], Set[int]]:
        """
        Greedy top down OR branching algorithm. Starts from all the branched activities (targets or sources)
        and repeatedly removes the one with the smallest contribution(the number of traces covered by
       only that activity) until at most max_branches activities are left.Ties are broken by keeping the
        alphabetical order of activities.

        Args:
            branch_traces: the branched activities of one group, each mapped to the set of traces satisfying
                its singular constraint
            max_branches: the maximum number of activities in the branched side

        Returns:
            the chosen activities and the set of traces covered by their union.
        """
        current = dict(branch_traces)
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


    @staticmethod
    def find_and_branches_bounded(branch_traces: Dict[str, Set[int]], max_branches: int, min_traces: float, next_traces: Optional[Dict[str, Dict[str, Set[int]]]] = None):
        """
        Greedy algorithm for AND Branching
        Starts with the pair of activities that share the most traces and then tries to add more activities while keeoing enough common traces(more or equal to min_traces)
        For chain templates activities must follow the order defined by the base template.
        Ties keep first set found

        Args:
            branch_traces: the branched activities of one group, each mapped to the set of traces satisfying
                its singular constraint
            max_branches: the maximum number of activities in the branched side
            min_traces: the minimum number of traces a constraint must cover
            next_traces(only for chain templates): for each activity the traces of the base
            template constraints it activates, e.g. {b: {c: traces of Response(b, c)}}; None for other templates

        Returns:
             the chosen activities (a set, or a list in sequence order for chain templates) and the set of traces that satisfy all of them
        """

        if not branch_traces:
            return set(), set()

        if len(branch_traces) == 1: #if only one activity, we can't create pairs so returns single activity with its traces
            activity = list(branch_traces)[0]
            return {activity}, set(branch_traces[activity])

        def number_of_traces(candidate):
            branch, traces = candidate
            return len(traces)

        if next_traces is None:
            is_chain = False
        else:
            is_chain = True

        candidates = []
        if not is_chain:
            for activity1,activity2 in combinations(branch_traces, 2):
                common_traces = branch_traces[activity1] & branch_traces[activity2] #find traces that are in both
                candidates.append(({activity1, activity2}, common_traces))
        else:
            # for chain each branch followed by an activity of the base template
            for activity, traces in branch_traces.items():
                for next_activity, next_activity_traces in next_traces.get(activity, {}).items():
                    common_traces = traces & next_activity_traces
                    if common_traces:
                        candidates.append(([activity, next_activity], common_traces))

        if not candidates:
            return set(), set()

        best_branches, best_traces = max(candidates, key = number_of_traces)
        number_of_branches = 2

        while candidates and number_of_branches <= max_branches:
            current_branches, current_traces = max(candidates, key = number_of_traces)

            if len(current_traces) < min_traces:
                break

            best_branches = current_branches
            best_traces = current_traces

            candidates = []
            if not is_chain:
                for activity in branch_traces:
                    if activity in best_branches:
                        continue
                    common_traces = branch_traces[activity] & best_traces
                    if len(common_traces) > 1:
                        candidates.append((best_branches|{activity}, common_traces))
            else:
                # chain case: continue the sequence from the last activity
                last_activity = best_branches[-1]
                for next_activity, next_activity_traces in next_traces.get(last_activity, {}).items():
                    if next_activity in best_branches:
                        continue
                    common_traces = best_traces & next_activity_traces
                    if common_traces:
                        candidates.append((best_branches + [next_activity], common_traces))

            number_of_branches += 1

        return best_branches, best_traces


    @staticmethod
    def find_xor_branches_bounded(branch_traces: Dict[str, Set[int]], max_branches: int, min_traces: float, next_traces: Optional[Dict[str, Dict[str, Set[int]]]] = None):
        """
        Greedy Bottom Up XOR branching. Starts from the pair of activities with the most traces where exactly one of them
        holds, then adds one activity at a time as long as these traces are at least min_traces.
        For chain templates activities must follow the order defined by the base template.
        The starting set is the first pair found.

        Args:
            branch_traces: the branched activities of one group, each mapped to the set of traces satisfying its singular constraint
            max_branches: the maximum number of activities in the branched side
            min_traces: the minimum number of traces a constraint must cover
            next_traces(only for chain templates): for each activity the traces of the base
            template constraints it activates, e.g. {b: {c: traces of Response(b, c)}}; None for other templates

        Returns:
            the chosen activities (a set, or a list in sequence order for chain templates) and the set of traces obtained with the symmetric difference.
        """
        if not branch_traces:
            return set(), set()

        if len(branch_traces) == 1:
            activity = list(branch_traces)[0]
            return {activity}, set(branch_traces[activity])

        def number_of_traces(candidate):
            branch, traces = candidate
            return len(traces)

        if next_traces is None:
            is_chain = False
        else:
            is_chain = True

        candidates = []
        if not is_chain:
            # every pair of branches, with the traces where exactly one holds
            for activity1, activity2 in combinations(branch_traces, 2):
                exclusive_traces = branch_traces[activity1] ^ branch_traces[activity2]
                candidates.append(({activity1, activity2}, exclusive_traces))
        else:
            #for chain each branch followed by an activity of the base template
            for activity, traces in branch_traces.items():
                for next_activity, next_activity_traces in next_traces.get(activity, {}).items():
                    exclusive_traces = traces ^ next_activity_traces
                    if exclusive_traces:
                        candidates.append(([activity, next_activity], exclusive_traces))

        if not candidates:
            return set(), set()


        best_branches, best_traces = candidates[0] # starts from the first candidate
        number_of_branches = 2

        while candidates and number_of_branches <= max_branches: # grow the best set one branch at a time
            current_branches, current_traces = max(candidates, key=number_of_traces)

            if len(current_traces) < min_traces:
                break

            best_branches, best_traces = current_branches, current_traces

            candidates = []
            if not is_chain:
                #try adding each remaining branch to the best set
                for activity in branch_traces:
                    if activity in best_branches:
                        continue
                    exclusive_traces = best_traces ^ branch_traces[activity]
                    if len(exclusive_traces) > 1:
                        candidates.append((best_branches | {activity}, exclusive_traces))
            else:
                last_activity = best_branches[-1]
                for next_activity, next_activity_traces in next_traces.get(last_activity, {}).items():
                    if next_activity in best_branches:
                        continue
                    exclusive_traces = best_traces ^ next_activity_traces
                    if exclusive_traces:
                        candidates.append((best_branches + [next_activity], exclusive_traces))

            number_of_branches += 1

        return best_branches, best_traces



    def run(self, policy: BranchingPolicy = BranchingPolicy.OR, side: BranchingSide =BranchingSide.TARGET) -> BranchedDeclareModel:
        """
        Discovers target and source-branched constraints. For now only the OR policy is implemented.

        Returns:
            a BranchedDeclareModel with the discovered constraints and their support.
        """
        policy = BranchingPolicy(policy)
        side = BranchingSide(side)
        n = self.event_log.get_length()
        min_traces = self.min_support * n

        groups =  self.compute_trace_sets(side)

        # chain AND and XOR need the base template grouped by activation (first activity)
        if policy in (BranchingPolicy.AND, BranchingPolicy.XOR):
            if side == BranchingSide.TARGET:
                activation_groups = groups
            else:
                activation_groups = self.compute_trace_sets(BranchingSide.TARGET)

        model = BranchedDeclareModel() #empty branch-declare model
        used_activities = set() #activities present in found constraints

        for (template_name, fixed), branch_traces in groups.items():
            is_chain = template_name.startswith("CHAIN")

            if policy == BranchingPolicy.OR:
                branches, traces = self.find_or_branches_bounded(branch_traces, self.max_branches)  #finds activities and covered traces

            elif policy in (BranchingPolicy.AND, BranchingPolicy.XOR):
                next_traces = None
                if is_chain:
                    base_template = template_name.removeprefix("CHAIN_")
                    next_traces = {activity: activation_groups.get((base_template, activity), {})
                                   for activity in self.activities}
                if policy == BranchingPolicy.AND:
                    branches, traces = self.find_and_branches_bounded(branch_traces, self.max_branches,
                                                                      min_traces, next_traces)
                else:
                    branches, traces = self.find_xor_branches_bounded(branch_traces, self.max_branches,
                                                                      min_traces, next_traces)
            if policy == BranchingPolicy.XOR:
                for activity, activity_traces in branch_traces.items():
                    if len(activity_traces) >= min_traces:
                        if side == BranchingSide.TARGET:
                            singular_activities = [fixed, activity]
                        else:
                            singular_activities = [activity, fixed]
                        model.constraints.append({"template": DeclareModelTemplate[template_name],
                                                  "activities": singular_activities,
                                                  "condition": ("", "", ""),
                                                  "branching": None,
                                                  "support": len(activity_traces) / n,
                                                  "traces": activity_traces})
                        used_activities.update([fixed, activity])
                if len(branches) < 2: # one branch only, same as the singular constraint, already added
                    continue

            if len(traces) < min_traces :
                continue

            if policy != BranchingPolicy.OR and is_chain:
                branches = list(branches)
            else:
                branches = sorted(branches)


            if side == BranchingSide.TARGET:
                activities = [fixed, branches]
            else:
                activities = [branches, fixed]
            model.constraints.append({"template": DeclareModelTemplate[template_name],
                                        "activities": activities,
                                        "condition": ("", "", ""),
                                        "branching": {"side": side, "policy": policy},
                                        "support": len(traces) / n,
                                        "traces": traces})
            used_activities.update([fixed, *branches])
        model.activities = sorted(used_activities) #only activities used in the constraints instead of the whole log, can be changed
        model.set_constraints()
        self.process_model = model
        return model