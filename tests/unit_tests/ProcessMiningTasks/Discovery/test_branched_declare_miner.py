import unittest
from pathlib import Path

from Declare4Py.D4PyEventLog import D4PyEventLog
from Declare4Py.ProcessMiningTasks.Discovery.BranchedDeclareMiner import BranchedDeclareMiner
from Declare4Py.ProcessModels.DeclareModel import DeclareModelTemplate
from Declare4Py.ProcessModels.BranchedDeclareModel import BranchingSide, BranchingPolicy

LOG_PATH = Path(__file__).resolve().parents[3] / "test_logs" / "branched_example.xes"

# Traces of the log (index: case name, activities):
# 0: case 1, Submit, Approve, Complete
# 1: case 2: Submit, Review, Approve, Transact
# 2: case 3: Submit, Review, Reject


class TestBranchedDeclareMiner(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.log = D4PyEventLog(case_name="case:concept:name")
        cls.log.parse_xes_log(str(LOG_PATH))


    def test_trace_sets_singular(self):
        #checks that the groups for singular binary constraints are created correctly
        miner = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                    templates=[DeclareModelTemplate.RESPONSE], max_branches=2,
                                    verbose=False)
        groups = miner.compute_trace_sets()
        expected = {"Approve": {0, 1},"Complete": {0}, "Reject": {2}, "Review": {1, 2}, "Transact": {1}}
        self.assertEqual(groups[("RESPONSE", "Submit")], expected)

    def test_or_branching(self):
        # Transact covers only trace 1, which Approve covers too: its contribution is 0, so it should be removed
        targets = {
            "Approve": {0, 1},
            "Transact": {1},
            "Reject": {2}
        }
        branches, traces = BranchedDeclareMiner.find_or_branches_bounded(targets, max_branches=2)

        self.assertEqual(branches, {"Approve", "Reject"})
        self.assertEqual(traces, {0, 1, 2})

    def test_or_support(self):
        #checks that the or constraint satisfies at least the same amount of traces as its singular targets/sources
        miner = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                    templates=[DeclareModelTemplate.RESPONSE], max_branches=2,
                                    verbose=False)
        groups = miner.compute_trace_sets()
        model = miner.run()

        for constraint in model.constraints:
            source, targets = constraint["activities"]
            for t in targets:
                single_traces = groups[(constraint["template"].name, source)][t]

                self.assertGreaterEqual(len(constraint["traces"]), len(single_traces))

    def test_serialization(self):
        #checks constraints generated correctly
        model = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                    templates=[DeclareModelTemplate.RESPONSE], max_branches=2,
                                    verbose=False).run()
        expected = "Response[Submit, OR{Complete, Review}] | | |"
        self.assertIn(expected, model.serialized_constraints)



    def test_source_branched_or(self):
        #checks that it works also for source branched constraints
        miner = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                    templates=[DeclareModelTemplate.RESPONSE], max_branches=2,
                                    verbose=False)
        groups = miner.compute_trace_sets(BranchingSide.SOURCE)
        expected = {"Submit": {0, 1}, "Review": {1}}
        self.assertEqual(groups[("RESPONSE", "Approve")], expected)
        model = miner.run(side=BranchingSide.SOURCE)
        expected_constraint = "Response[OR{Review, Submit}, Approve] | | |"
        self.assertIn(expected_constraint, model.serialized_constraints)

    def test_and_branching(self):
        targets = {"Approve": {0, 1, 2, 3}, "Review": {0, 1, 2}, "Notify": {1, 2, 3}, "Archive": {3}}
        # nr branches = 2: best pair is Approve and Review (3 traces in common)
        self.assertEqual(BranchedDeclareMiner.find_and_branches_bounded(targets, 2, 2),
                         ({"Approve", "Review"}, {0, 1, 2}))
        # nr branches = 2: adding Notify results in 2 traces, enough for min_traces = 2
        self.assertEqual(BranchedDeclareMiner.find_and_branches_bounded( targets, 3, 2),
                         ({"Approve", "Review", "Notify"}, {1, 2}))
        # min_traces = 3: adding Notify drops to 2 traces, so it stops at approve and review
        self.assertEqual(BranchedDeclareMiner.find_and_branches_bounded(targets, 3, 3),
                         ({"Approve", "Review"}, {0, 1, 2}))

    def test_and_branching_chain(self):
        # ChainResponse traces for each branch, and Response traces from each activity
        branch_traces = {"B": {0, 1, 2}, "D": {3}}
        next_traces = {"B": {"C": {0, 1}, "E": {2}}, "C": {"F": {0, 1}}, "D": {"C": {3}}}
        # nr_branches = 2: B then C
        self.assertEqual(BranchedDeclareMiner.find_and_branches_bounded(branch_traces, 2, 2, next_traces),
                         (["B", "C"], {0, 1}))
        # nr_branches = 3: the sequence continues from C with F
        self.assertEqual(BranchedDeclareMiner.find_and_branches_bounded(branch_traces, 3, 2, next_traces),
                         (["B", "C", "F"], {0, 1}))
        # min_traces = 3: B then C has only 2 traces, keep starting pair
        self.assertEqual(BranchedDeclareMiner.find_and_branches_bounded(branch_traces, 3, 3, next_traces),
                         (["B", "C"], {0, 1}))

    def test_xor_branching(self):
        branch_traces = {"A": {0}, "B": {1}, "C": {2}, "D": {0, 1}}
        # nr_branches = 2: C xor D holds in 0, 1, 2 (best pair)
        self.assertEqual(BranchedDeclareMiner.find_xor_branches_bounded(branch_traces, 2, 2),
                         ({"C", "D"}, {0, 1, 2}))
        # nr_branches = 3: adding A removes trace 0 (now two branches hold there)
        self.assertEqual(BranchedDeclareMiner.find_xor_branches_bounded(branch_traces, 3, 2),
                         ({"A", "C", "D"}, {1, 2}))
        # min_traces = 3: adding a branch drops to 2 traces, keep the pair
        self.assertEqual(BranchedDeclareMiner.find_xor_branches_bounded(branch_traces, 3, 3),
                         ({"C", "D"}, {0, 1, 2}))

    def test_single_branch_equals_standard(self):
        # with only Submit and Approve, every group has a single branch, so the branched constraint must be the standard Response(Submit, Approve)
        expected_traces = {0, 1}  # case1 and case2: Submit followed by Approve

        for policy in [BranchingPolicy.OR, BranchingPolicy.AND]:
            miner = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                         templates=[DeclareModelTemplate.RESPONSE],
                                         activities=["Submit", "Approve"],
                                         max_branches=2, verbose=False)
            model = miner.run(policy=policy)

            self.assertEqual(len(model.constraints), 1)
            constraint = model.constraints[0]
            self.assertEqual(constraint["activities"], ["Submit", ["Approve"]])
            self.assertEqual(constraint["traces"], expected_traces)
            self.assertAlmostEqual(constraint["support"], 2 / 3)

        # with XOR the single branch is not repeated, only the standard constraint is kept
        miner = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                     templates=[DeclareModelTemplate.RESPONSE],
                                     activities=["Submit", "Approve"],
                                     max_branches=2, verbose=False)
        model = miner.run(policy=BranchingPolicy.XOR)
        self.assertEqual(len(model.constraints), 1)
        self.assertIsNone(model.constraints[0]["branching"])
        self.assertIn("Response[Submit, Approve] | | |", model.serialized_constraints)

if __name__ == "__main__":
    unittest.main()