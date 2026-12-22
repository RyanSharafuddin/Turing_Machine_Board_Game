import pickle, os
from fractions import Fraction
import numpy as np
import git
from rich.table import Table
from rich.text import Text
# My imports
from ..core.config import *
from ..core.definitions import *
from ..core.display import MODE_NAMES, Solver_Displayer
from ..core import display
from ..core.rules import rcs_deck
from ..core import solver
from . import website

# NOTE: Problem IDs should not contain lowercase letters, so that the user can specify either lowercase or uppercase letters when they request a problem.
_ACCEPTABLE_MODES = ["S", "E", "N"]
def _problem_info_text_file_to_dict(filename):
    if not os.path.isfile(filename):
        file_dir = os.path.dirname(filename)
        if not os.path.exists(file_dir):
            os.makedirs(file_dir)
        with open(filename, 'w') as f:
            pass # created an empty file
        return dict()
    d = dict()
    with open(filename, 'r') as prob_info_text_file:
        for line in prob_info_text_file:
            line = [item.strip() for item in line.split(PROB_INFO_SEPARATOR)]
            d[line[0]] = line[1:]
    return d
def _add_problem_to_both_dicts(problem: Problem):
    """
    Adds problem to ID_TO_PROBLEM_DICT and also PREFIX_ID_TO_PROBLEM_LIST_DICT, which is a pre-requisite for getting the problem with _get_local_problem_by_id.
    """
    _ID_TO_PROBLEM_DICT[problem.identity] = problem
    _add_problem_to_prefix_id_dict(problem)
def _read_user_problems_from_file(f_name):
    """ Reads user problems from a file line by line and returns a list of them """
    l = []
    if not os.path.exists(f_name):
        with open(f_name, 'w') as f:
            pass # create the file if it doesn't exist
        return l
    with open(f_name, 'r') as f:
        for line in f:
            if(line.strip()):
                p = eval(line)
                if not isinstance(p, Problem):
                    console.print("[b red]WARN[/b red]: There are things in the user problem text file that are not Problems.")
                    continue
                l.append(p)
    return(l)
def _add_problem_to_prefix_id_dict(problem: Problem):
    identity = problem.identity
    for i in range(len(identity)):
        prefix: str = identity[:i+1]
        if not(identity.endswith('_N') or identity.endswith('_S')):
            pref_add = prefix
        elif(len(prefix) + 2 <= len(identity)):
            pref_add = f'{prefix}_{identity[-1]}'
        else:
            break
        if(pref_add in _PREFIX_ID_TO_PROBLEM_LIST_DICT):
            _PREFIX_ID_TO_PROBLEM_LIST_DICT[pref_add].append(problem)
        else:
            _PREFIX_ID_TO_PROBLEM_LIST_DICT[pref_add] = [problem]
def _user_input_to_triplet(s:str):
    """ helper function for _get_problem_from_user_string """
    l = s.split()
    if(len(l) < 3):
        console.print(f"Error: '{s}' cannot be interpreted as a problem description.")
        return(None)
    if(l[-1].upper() not in _ACCEPTABLE_MODES):
        l.append('S') # assume mode 
    return(l[0], ' '.join(l[1:len(l)-1]), l[-1])
def _process_problem_input_from_user(p_id, rc_nums_str, mode_str):
    """ helper function for _get_problem_from_user_string """
    problem_id = p_id.upper()
    if(problem_id in _ID_TO_PROBLEM_DICT):
        console.print(f"Error: There already exists a problem with ID '{problem_id}'")
        print("Note that problem IDs are not case-sensitive.")
        print(f"Returning the pre-existing problem with ID: '{problem_id}' instead.")
        return(_ID_TO_PROBLEM_DICT[problem_id])
    if(problem_id.endswith("_S") or problem_id.endswith("_N")):
        print("Error: Don't end problem IDs with '_S' or '_N'.")
        return(None)
    rcs_nums_strs_list = rc_nums_str.split()
    rc_nums = []
    for rc_num_str in rcs_nums_strs_list:
        try:
            rc = int(rc_num_str)
            rc_nums.append(rc)
            if(not rc in rcs_deck):
                console.print(f"Error: rule card {rc} is not defined in the rule card deck.")
                return(None)
        except ValueError:
            print(f"Error: '{rc_num_str}' cannot be interpreted as a rule card number.")
            return(None)
    if len(set(rc_nums)) != len(rc_nums):
        print(f"Error: Each rule card can only appear once in a problem.")
        return(None)
    mode = get_mode_from_user(mode_str)
    if(mode is None):
        print(f"Error: {mode_str} could not be interpreted as a mode.")
        return(None)
    if((mode == 1) and ((len(rc_nums) % 2) != 0)):
        print("Error: In Extreme mode, there should be an even number of rule cards.")
        return(None)
    p = Problem(identity=problem_id, rc_nums_list=rc_nums, mode=int(mode))
    s = solver.Solver(p)
    if not s.full_cwas_list:
        sd = Solver_Displayer(s)
        sd.print_problem(s.rcs_list, p)
        console.print(f"[b red]Error[/b red]. This is an invalid problem with no solutions.")
        return(None)
    _add_problem_to_both_dicts(p)
    _write_user_problem_to_file(USER_PROBS_FILE_NAME, p)
    other_version_problem = get_other_version_problem(p)
    if other_version_problem:
        _add_problem_to_both_dicts(other_version_problem)
        _write_user_problem_to_file(USER_PROBS_FILE_NAME, other_version_problem)
    return(p)
def _write_user_problem_to_file(f_name, p: Problem):
    with open(f_name, "a+") as f:
        f.write(repr(p))
        f.write("\n")
def _get_sec_col_item(p: Problem):
    """
    Given a problem, get the renderable (string or Text) that should be displayed in the second column of the problem table for that problem. Either the rule card numbers or the number of verifiers. Used in print_all_local_problems().
    """
    if SHOW_ALL_RCS:
        if((p.mode == EXTREME) and STACK_EXTREME_RULE_CARDS):
            top_row = ''
            bottom_row = ''
            for rc_index in range(len(p.rc_nums_list) // 2):
                top_row += f'{p.rc_nums_list[2 * rc_index]:>2}' + ' '
                bottom_row += f'{p.rc_nums_list[2 * rc_index + 1]:>2}' + ' '
            result = top_row.rstrip() + '\n' + bottom_row.rstrip()
        else:
            result = ' '.join([f'{n:>2}' for n in p.rc_nums_list])
    else:
        num_verifiers = len(p.rc_nums_list) // (2 if (p.mode == EXTREME) else 1)
        result = Text(f'{num_verifiers}', style=NUM_V_COLORS[num_verifiers - 4])
    return result
def _get_other_version_id(p: Problem):
    if p.identity.endswith(("_S", "_N")):
        return p.identity[:-2]
    if p.mode == STANDARD:
        return f"{p.identity}_N"
    if p.mode == NIGHTMARE:
        return f"{p.identity}_S"
    return None
def _get_local_problem_by_id(problem_id: str):
    """
    Get a local problem (one currently in ID_TO_PROBLEM_DICT and PREFIX_ID_TO_PROBLEM_LIST_DICT) and return it. Note that the way the prefix id dict works, you can get a problem with just its prefix. For example, you can get problem F435FE by asking for problem f43. It even handles the _S and _N suffixes, so you can get F435FE_N by asking for f43_N, or f4345_N, or etc. If there are multiple problems that share a prefix, this function will display a list of them and ask for user input to disambiguate.
    """
    problem_id = problem_id.upper()
    problem_list = _PREFIX_ID_TO_PROBLEM_LIST_DICT.get(problem_id, [])
    if(not problem_list):
        console.print(
            f"[b red]Error[/b red]: The problem ID requested '{problem_id}' is not defined locally. Use -w to get a problem from the web.",
            justify="center"
        )
        return(None)
    if(len(problem_list) > 1):
        print(f"There are multiple problems {problem_id} could refer to. Here they are:\n")
        for(index, problem) in enumerate(problem_list, start=1):
            console.print(index, ": ", problem, sep="", end="")
        a = int(input("\nWhich one would you like?\n> "))
        return(problem_list[a - 1])
    return(problem_list[0])
def _get_problem_from_user_string(s):
    """
    Make a problem out of a single user input string, add it to the problem dicts and the text file of user problems, and return it. If the problem is standard or nightmare mode, make a corresponding nightmare or standard mode problem with the same prefix + _N or _S and add that to the problem dictionaries and user file too. If the problem is invalid in some way, do not add the problem to anything and return None.
    """
    intermediate = _user_input_to_triplet(s)
    if(intermediate is None):
        return(None)
    return(_process_problem_input_from_user(*intermediate))

def get_problem_sort_key(p: Problem):
    return ( # criteria to sort problems in table by.
        p.mode,
        get_num_verifiers(p),
        _PICKLED_PROB_INFO_DICT.get(p.identity, (inf, (inf, inf)))[1], # cost to solve
        p.identity
    )
def add_problem_to_known_problems(p: Problem, ignore_warning=False):
    """
    Add problem to the ids dict and the prefixes dict that problems uses to retrieve problems, and also add it to the file of user problems. Return the problem.

    If the problem ID already exists, do not add the problem to the dicts or the file.
    In this case, if ignore warning is on, will just return the problem (without adding it to the dicts or file).

    If ignore warning is off and the ID already exists, print an error message and return None.
    """
    if(p.identity in _ID_TO_PROBLEM_DICT):
        if(not ignore_warning):
            print(f"Could not add {p.identity} to known problems because a problem with that ID already exists.")
            return(None)
        else:
            return(p)
    else:
        _add_problem_to_both_dicts(p)
        _write_user_problem_to_file(USER_PROBS_FILE_NAME, p)
        return(p)
def get_other_version_problem(p: Problem):
    """
    If `p` is of standard mode or nightmare mode, return a new Problem of the other mode, with the same id but with _S or _N added. If `p` is of extreme mode, return None
    """
    if((p.mode == STANDARD) or (p.mode == NIGHTMARE)):
        other_version_mode = NIGHTMARE if (p.mode == STANDARD) else STANDARD
        other_version_suffix = "_S" if (other_version_mode == STANDARD) else "_N"
        other_version_problem = Problem(
            f"{p.identity}{other_version_suffix}", p.rc_nums_list, other_version_mode
        )
        return other_version_problem
    return None
def get_num_verifiers(p: Problem):
    return (len(p.rc_nums_list) // (2 if (p.mode == EXTREME) else 1))
def get_mode_num_vs_and_sort_key_from_pid(p_id):
    p = _ID_TO_PROBLEM_DICT.get(p_id)
    if (p is None):
        return (None, None, None)
    return (p.mode, get_num_verifiers(p), get_problem_sort_key(p))
def get_mode_Text(mode):
    # NOTE: mode must be 0, 1, or 2, NOT 'S', 'E', or 'N'
    return Text(MODE_NAMES[mode][0], style=STANDARD_EXTREME_NIGHTMARE_MODE_COLORS[mode])

def print_all_local_problems():
    """
    Print the table that lists all locally available problems.
    """
    branch_name = (
        f' ({git.Repo(os.getcwd(), search_parent_directories=1).active_branch.name})'
        if SHOW_BRANCH_NAME
        else ""
        )
    table = Table(
        title=f"Available Local Problems{branch_name}",
        title_style="bright_white",
        header_style=PROBLEM_TABLE_HEADER_COLOR,
        border_style=PROBLEM_TABLE_BORDER,
        row_styles=["", "on #1c1c1c"],
        )
    sec_col_title = Text("Rule Cards List" if SHOW_ALL_RCS else "# Vs", justify="center")
    sec_col_justify = "left" if SHOW_ALL_RCS else "left"
    table.add_column(Text("ID", justify="center"), justify="right", style=PROBLEM_ID_COLOR)
    table.add_column(sec_col_title, justify=sec_col_justify, style=RULE_CARD_NUMS_COLOR)
    table.add_column(Text("Mode", justify="center"))
    table.add_column(Text("Comments", justify="center"))
    table.add_column(Text("Time", justify="center"), justify="right")
    table.add_column(Text("Cost", justify="center"), justify="right")
    if SHOW_COST_OTHER:
        table.add_column(Text("Cost Other", justify="center"), justify="center")
    table.add_column(Text("GB Used", justify="center"), justify="right")
    probs_list = sorted(_ID_TO_PROBLEM_DICT.values(), key=get_problem_sort_key)
    for (problem_index, p) in enumerate(probs_list):
        time_pickle = _PICKLED_PROB_INFO_DICT.get(p.identity, (None, None, -1))
        # don't unpack tuple. This way, can put more items in tuple without breaking program.
        time_pickle_seconds = time_pickle[0]
        cost = time_pickle[1]
        bytes_used = time_pickle[2]
        gigabytes_Text = display.get_gigabytes_Text(bytes_used)
        time_pickle_str = "" if (time_pickle_seconds is None) else f"{time_pickle_seconds:,}"
        cost_text = display.get_expected_cost_Text(cost)
        sec_col_item = _get_sec_col_item(p)
        row_args = [
            p.identity,
            sec_col_item,
            get_mode_Text(p.mode),
            _PROBLEM_INFO_FROM_TEXT.get(p.identity, [""])[0],
            Text(time_pickle_str, style=""),
            cost_text
        ]
        if SHOW_COST_OTHER:
            row_args.append(
                display.get_expected_cost_Text(
                    _PICKLED_PROB_INFO_DICT.get(_get_other_version_id(p), (None, None))[1]
                )
            )
        row_args.append(gigabytes_Text)
        table.add_row(*row_args)
        if(p.mode < 2) and (probs_list[problem_index +1].mode != p.mode):
            table.add_section()
    console.print(table, justify="center")
def get_mode_from_user(user_mode_str):
    """
    Given a mode string that is one of '0', '1', '2', or 'S', 'E', or 'N', (or the lowercase letters of those) return an integer 0, 1, or 2.
    Return None if the mode is not one of those things.
    If the mode is not one of those things and it's also not None, print an error message.

    Needed by controller to send mode to website.py.
    """
    if(user_mode_str is None):
        return(None)
    mode_int_strs = ['0', '1', '2']
    if(user_mode_str in mode_int_strs):
        return(mode_int_strs.index(user_mode_str))
    if(user_mode_str.upper() in _ACCEPTABLE_MODES):
        return(_ACCEPTABLE_MODES.index(user_mode_str.upper()))
    print(f"'{user_mode_str}' cannot be interpreted as a mode.")
    return(None)
def pre_process_p_id(p_id: str):
    """
    Given a problem ID string, process it by removing any '#'s or whitespace and capitalizing all letters. Return None if given None.

    Useful in problems.py and also in dealing with web input/output in website.py.
    """
    if(p_id is None):
        return None
    p_id = p_id.replace("#", "")
    p_id = p_id.upper()
    p_id = ''.join(p_id.split())
    return p_id
def solver_pickle_filename_from_id(identity):
    """
    Given a problem identity, return the filename of the file where the pickled solver info is to be stored.
    Stored in f"{PICKLE_DIRECTORY}/{identity}.bin"
    """
    identity = pre_process_p_id(identity)
    f_name = f"{PICKLE_DIRECTORY}/{identity}.bin"
    return f_name
def pickle_solved_solver_info(s: solver.Solver):
    """Pickles the solver info from a *solved* solver. Overwrites any existing pickle file."""
    f_name = solver_pickle_filename_from_id(s.problem.identity)
    if not os.path.exists(PICKLE_DIRECTORY):
        os.makedirs(PICKLE_DIRECTORY)
    with open(f_name, 'wb') as f:
        console.print(Text.assemble("\nPickling ", display.get_filename_text(f_name), ". . ."))
        solver_info_to_save = s.get_info_to_save()
        pickle.dump(solver_info_to_save, f, protocol=pickle.HIGHEST_PROTOCOL)
    console.print("Done.")
    update_pickled_time_dict_if_necessary(s)

def update_pickled_time_dict_if_necessary(s: solver.Solver):
    """
    If the solver s just solved a new problem or set a new record, note this down in the pickled time dict. Also, if any problems were deleted from the user file since the last time this happened, delete them from the pickled time dict.
    """
    time_pickle = _PICKLED_PROB_INFO_DICT.get(s.problem.identity, (None, None, -1, -1, -1))
    # don't unpack. This is more robust
    previous_best_time = time_pickle[0]
    previous_cost = time_pickle[1]
    previous_memory_bytes = time_pickle[2]
    previous_num_states = time_pickle[3]
    previous_num_begin_round_states = time_pickle[4]
    p_ids_to_delete = [p_id for p_id in _PICKLED_PROB_INFO_DICT if not(p_id in _ID_TO_PROBLEM_DICT)]
    for p_id in p_ids_to_delete:
        del(_PICKLED_PROB_INFO_DICT[p_id])
    changed_time = (previous_best_time is None) or (s.seconds_to_solve < previous_best_time)
    if changed_time and (previous_best_time is not None):
        console.print(
            f"This solver beat the previous record by {previous_best_time - s.seconds_to_solve:,} seconds."
        )
    changed_cost = (previous_cost != s.expected_cost) # Fractions have perfect accuracy
    if (previous_cost is not None) and changed_cost:
        console.print("Warn:", style=SMALL_WARN)
        console.print(
            f"The cost on this solver run is not approximately equal to the cost on the pickled solver run. This may be acceptable.\nCost this time: {s.expected_cost}.\nCost last time: {previous_cost}."
        )
    changed_mem = (
        (previous_memory_bytes != s.size_of_evaluations_cache_in_bytes)
        and (s.size_of_evaluations_cache_in_bytes != -1)
    )
    if (
        changed_mem and (previous_memory_bytes != -1)
    ):
        console.print(
            Text("Warn:", style=SMALL_WARN),
            "The memory used by this solver is different from the memory used by the solver last time. This may be acceptable.",
            f"Memory used this time: {s.size_of_evaluations_cache_in_bytes:,}",
            f"Memory used last time: {previous_memory_bytes:,}",
            sep="\n"
        )
    changed_num_states = (previous_num_states != s.num_states) and (s.num_states != -1)
    changed_num_begin_round_states = (
        (previous_num_begin_round_states != s.num_begin_round_states)
        and (s.num_begin_round_states != -1)
    )
    if (changed_num_states and (previous_num_states != -1)):
        console.print(
            Text("Warn:", style=SMALL_WARN),
            "The number of remembered states differs from last time. This may be acceptable.",
            f"States remembered this time: {s.num_states:,}",
            f"States remembered last time: {previous_num_states:,}",
            sep="\n"
        )
    if (changed_num_begin_round_states and (previous_num_begin_round_states != -1)):
        console.print(
            Text("Warn:", style=SMALL_WARN),
            "The number of remembered begin-round states differs from last time. This may be acceptable.",
            f"Begin-round states remembered this time: {s.num_begin_round_states:,}",
            f"Begin-round states remembered last time: {previous_num_begin_round_states:,}",
            sep="\n"
        )
    changed_states = changed_num_states or changed_num_begin_round_states
    update_this_problem = ((changed_time or changed_cost) or (changed_mem or changed_states))
    if(bool(p_ids_to_delete) or update_this_problem):
        print(f"Pickling problem info dict . . .")
        if update_this_problem:
            mem_to_write = s.size_of_evaluations_cache_in_bytes if changed_mem else previous_memory_bytes
            seconds_to_write = s.seconds_to_solve if changed_time else previous_best_time
            num_states_to_write = s.num_states if changed_num_states else previous_num_states
            num_begin_round_states_to_write = (
                s.num_begin_round_states
                if changed_num_begin_round_states
                else previous_num_begin_round_states
            )
            _PICKLED_PROB_INFO_DICT[s.problem.identity] = (
                seconds_to_write,
                s.expected_cost,
                mem_to_write,
                num_states_to_write,
                num_begin_round_states_to_write,
            )
        f = open(PROB_INFO_PICKLE_FILE_NAME, "wb")
        pickle.dump(_PICKLED_PROB_INFO_DICT, f, protocol=pickle.HIGHEST_PROTOCOL)
        f.close()
        print("Done pickling the problem info dict.")
def get_best_time(problem: Problem):
    """
    Return the number of seconds of the best recorded solver performance on this problem, or inf if there is no recorded performance.
    """
    return _PICKLED_PROB_INFO_DICT.get(problem.identity, (inf, None))[0]
def get_perfect_prob_solver_info(p: Problem):
    """
    NOTE: Future versions might be extended to return more info in the tuple, but the 0th and 1st items are guaranteed to always be as described below.

    WARN: items may be None

    Returns
    -------
    (best_time, best_cost)

    best_time: int
        The best time it has taken to solve this problem, or None if it has not been solved before.

    best_cost: (float, float)
        The expected cost if solving this problem perfectly, or None if it has not been solved before.
    """
    num_items_to_return = 2
    return _PICKLED_PROB_INFO_DICT.get(p.identity, (None,) * num_items_to_return)
def get_all_matching_problems(mode=None, num_vs=None):
    """
    Return a list of all problems that have a mode of `mode` and `num_vs` number of verifiers. If an arg is None, match that argument with all problems.
    """
    l = []
    p: Problem
    for p in _ID_TO_PROBLEM_DICT.values():
        if (
            ((mode is None) or (p.mode == mode))
            and ((num_vs is None) or (get_num_verifiers(p) == num_vs))
        ):
            l.append(p)
    l.sort(key=get_problem_sort_key)
    return l
def get_requested_problem(
        p_id=None,
        web=False,
        mode=None,
        level=None,
        verifiers=None,
        new_problem=None
    ) -> Problem:
    """
    Given arguments directly from the argument parser, returns the Problem that corresponds to those arguments, or displays an error message and exits if there isn't a corresponding Problem. If it's a user-defined problem or a problem obtained from the web, add it to the text file of problems. If a user-defined problem or web problem is standard or nightmare mode, make a corresponding problem in the other mode and add that to the text file too. If no p_id is given, just display the table of all local problems.
    """
    p_id = pre_process_p_id(p_id)
    if web:
        p = website.get_web_problem(p_id, mode, level, verifiers)
        if p is None:
            console.print(
                Text("Error", "b red"),
                f": Could not successfully retrieve the problem from the website. Exiting.",
                sep=""
            )
            exit()
        # TODO: consider not adding all web problems to known problems
        add_problem_to_known_problems(p, ignore_warning=True)
        other_version_problem = get_other_version_problem(p)
        if other_version_problem:
            add_problem_to_known_problems(other_version_problem, ignore_warning=True)
        return p
    if new_problem: # if no -n, this is None. If -n but no args, this is an empty list.
        p = _get_problem_from_user_string(' '.join(new_problem))
        if(p is None):
            console.print(
                "Here's an example of a valid problem input: 'python controller.py -n -d Fire 4 9 11 12 N'. The modes are (S)tandard, (E)xtreme, and (N)ightmare. Note that if no mode is included, standard mode will be assumed. Exiting."
            )
            exit()
        return p
    if(p_id is None):
        # no problem specified
        return None
    p = _get_local_problem_by_id(p_id)
    return p
def get_problem_stats_for_version(v_name) -> dict:
    """
    "Given a version name, returns that version's dictionary of problem stats.
    """
    prob_info_file_name = f"Outputs/Pickles/{v_name}/prob_info_pickle_file.bin"
    with open(prob_info_file_name, 'rb') as prob_info_dict_pickle:
        prob_info_dict : dict = pickle.load(prob_info_dict_pickle)
    return prob_info_dict

# NOTE: Any standard mode problem is now also a nightmare mode problem if just add "_N" to its problem id.
#       Also, any nightmare mode problem is a standard mode problem by adding "_S".

_all_problems = _read_user_problems_from_file(USER_PROBS_FILE_NAME)
_ID_TO_PROBLEM_DICT : dict[str:Problem] = {problem.identity: problem for problem in _all_problems}
if (len(_ID_TO_PROBLEM_DICT) < len(_all_problems)):
    console.print(
        f"[b red]WARN[/b red]! There are multiple problems with the same identity. Check {USER_PROBS_FILE_NAME}."
    )
_PREFIX_ID_TO_PROBLEM_LIST_DICT = dict()
for _problem in _ID_TO_PROBLEM_DICT.values():
    _add_problem_to_prefix_id_dict(_problem)

if not os.path.isfile(PROB_INFO_PICKLE_FILE_NAME):
    time_pickle_dir = os.path.dirname(PROB_INFO_PICKLE_FILE_NAME)
    if not os.path.exists(time_pickle_dir):
        os.makedirs(time_pickle_dir)
    _PICKLED_PROB_INFO_DICT = dict()
    with open(PROB_INFO_PICKLE_FILE_NAME, 'wb') as _f:
        pickle.dump(_PICKLED_PROB_INFO_DICT, _f, protocol=pickle.HIGHEST_PROTOCOL)
with open(PROB_INFO_PICKLE_FILE_NAME, 'rb') as _f:
    _PICKLED_PROB_INFO_DICT: dict = pickle.load(_f)
_PROBLEM_INFO_FROM_TEXT = _problem_info_text_file_to_dict(PROBLEM_INFO_TXT_FILE_NAME)
# _PROBLEM_INFO_FROM_TEXT is a dictionary. Call it d. d[full_problem_id] = [info items about problems]
# In that list l, l[0] is the comment about the problem. Currently, there is nothing else in l, but l is extensible without breaking the program.

# NOTE: _PICKLED_PROB_INFO_DICT[problem.identity] = (
#    time_taken_in_seconds, (round_cost, query_cost), bytes_used
# )
#        The tuple in the comment above can be extended to include additional info w/o breaking program.
# TODO: use a trie instead of the wildly inefficient prefix dict
# TODO: Put the problems and their pickles and comments and evaluations in an actual database, rather than some text files.