
from enum import Enum
from typing import List

from Declare4Py.ProcessModels.DeclareModel import DeclareModel


class BranchingPolicy(str, Enum):
    OR = "OR"
    AND = "AND"
    XOR = "XOR"


class BranchingSide(str, Enum):
    SOURCE = "SOURCE"  # first parameter is branched
    TARGET = "TARGET"  # second parameter is branched


class BranchedDeclareModel(DeclareModel):
    """
     Declare model supporting branched binary constraints.

    A branched constraint is a dictionary like the ones of DeclareModel, with the branched side as a list
    and an extra branching key

    example: Response(ER Registration, OR{CRP, Leucocytes})

        {"template": DeclareModelTemplate.RESPONSE,
         "activities": ["ER Registration", ["CRP", "Leucocytes"]],
         "condition": ("", "", ""),
         "branching": {"side": BranchingSide.TARGET, "policy": BranchingPolicy.OR},
         "support": 0.92}

    It is serialized as: Response[ER Registration, OR{CRP, Leucocytes}] | | |

    """

    @staticmethod
    def format_activities(constraint):
        """Returns the two parameters as strings, writing the branched side as POLICY{a, b}"""

        if constraint["branching"] is None:
            return list(constraint["activities"])  # singular constraints

        policy = constraint["branching"]["policy"]
        parts = []
        for side in constraint["activities"]:
            if isinstance(side, (list, tuple, set)):
                activities = ", ".join(side)
                parts.append(policy.value +"{" + activities + "}")
            else:
                parts.append(side)
        return parts

    def set_constraints(self):
        """Substitutes declare model method.
        Builds serialized_constraints from constraints (starting from empty list)"""
        self.serialized_constraints = []

        for constraint in self.constraints:
            template = constraint["template"]
            constraint_str = template.templ_str

            if template.supports_cardinality:
                constraint_str += str(constraint["n"])

            conditions = list(constraint["condition"])
            required_conditions = 3 if constraint["template"].is_binary else 2
            conditions.extend([""] * (required_conditions - len(conditions)))

            constraint_str += "[" + ", ".join(self.format_activities(constraint)) + "] |" + " |".join(conditions)
            self.serialized_constraints.append(constraint_str)