import time, git
from typing import NamedTuple
from fractions import Fraction
import numpy as np
from . import rules, config, solver_utils
from .definitions import *
from . import display

def make_initial_game_state(full_cwas_list):
    # cwa_set representation_change
    cwa_set = frozenset(range(len(full_cwas_list)))
    initial_game_state = Game_State(num_queries_this_round=0, proposal_used_this_round=None, cwa_set=cwa_set)
    return initial_game_state

class Info_To_Save(NamedTuple):
    """ Represents the info of Solver to be saved (pickled)."""
    problem                            : Problem
    evaluations_cache                  : dict
    expected_cost                      : tuple
    seconds_to_solve                   : int
    num_states                         : int
    num_begin_round_states             : int
    git_hash                           : str
    git_message                        : str
    size_of_evaluations_cache_in_bytes : int

class Solver:
    zero_frac = Fraction(0)
    double_zero_frac = (zero_frac, zero_frac)
    zero_one = (0, 1)
    double_zero = (0, 0)
    double_none = (None, None)
    double_one = (1, 1)
    double_inf = (inf, inf)
    start_search_cost = double_inf
    # (evdepth, cache_pruned, best_known_rq, optional_lower_bound_rq)
    end_game_cache_result = (inf, False, double_zero)
    end_game_calc_result = (end_game_cache_result, False)
    round_depth_cutoff_cache = (0, False, double_inf, double_one)
    round_depth_cutoff_calc = (round_depth_cutoff_cache, False)
    never_seen_cache_res = (-1, False, double_inf, double_zero)
    cache_res_lb_double_1 = (0, False, double_inf, double_one)

    premade_lower_bounds = [zero_one, double_one]
    premade_lb_cache_results = [
        (0, True, double_inf, zero_one),
        (0, False, double_inf, double_one)
    ]
    __slots__ = (
        "problem",
        "n_mode",
        "_evaluations_cache",
        "_cost_calculator",
        "rcs_list",
        "num_rcs",
        "flat_rule_list",
        "full_cwas_list",
        "initial_game_state",
        "qs_dict",
        "expected_cost",
        "seconds_to_solve",
        "size_of_evaluations_cache_in_bytes",
        "git_hash",
        "git_message",
        "num_states",
        "num_begin_round_states",
        "possible_rules_by_verifier",
        "bitset_type",
        "ndarr_dtype",
        "all_cwa_bitsets",
        "convert_working_gs_to_cache_gs",
        "num_concurrent_tasks",
        "depth_to_tasks_l",

        "_heuristic_func",

        "best_move",
        "put_cache_gs_in_new_ev_cache",

        "progress",
        "sd",
        "fail_on_warn",
        "consider_end_round_early",

        "unique_answers",
        "num_unique_answers",
        "cwas_i_ans_int",
        "cwas_i_ans_idx_np",
        "cwas_i_ans_idx_int",
        "calculate_call_id", # for debugging purposes
        "calculate_mem_usage",
    )
    def __init__(
            self,
            problem: Problem,
            fail_on_warn=False,
            consider_end_round_early=config.CONSIDER_END_ROUND_EARLY,
            calculate_mem_usage=config.CALCULATE_EVCACHE_MEM_USAGE,
            heuristic_func_index=config.STANDARD_HEURISTIC,
        ):
        self.problem             = problem
        self.n_mode              = (problem.mode == NIGHTMARE)
        self._evaluations_cache  = dict()
        self._cost_calculator    = solver_utils.calculate_expected_rq_wo_curr_move
        self.rcs_list            = rules.make_rcs_list(problem)
        self.num_rcs             = len(self.rcs_list)
        self.flat_rule_list      = rules.make_flat_rule_list(self.rcs_list)
        self.full_cwas_list      = solver_utils.make_full_cwas_list(self.n_mode, self.rcs_list)
        self.unique_answers      = sorted({cwa[-1] for cwa in self.full_cwas_list})
        self.num_unique_answers  = len(self.unique_answers)
        self.cwas_i_ans_idx_np   = solver_utils.get_ans_index_cwas(self.full_cwas_list, self.unique_answers)
        self.cwas_i_ans_idx_int  = [int(x) for x in self.cwas_i_ans_idx_np]
        self.cwas_i_ans_int      = [cwa[-1] for cwa in self.full_cwas_list]
        self.possible_rules_by_verifier = solver_utils.get_possible_rules_by_verifier(self)
        self.initial_game_state  = make_initial_game_state(self.full_cwas_list)
        self.best_move           = None
        self.qs_dict             = solver_utils.make_useful_qs_dict(self, self.initial_game_state)
        self.put_cache_gs_in_new_ev_cache = True
        if not self.full_cwas_list: # invalid problem with no solutions.
            return
        # NOTE: the flat_rule_list is *all* rules; not just all possible rules.
        self.bitset_type         = config.NIGHTMARE_BITSET_TYPE if self.n_mode else config.STANDARD_BITSET_TYPE
        self.ndarr_dtype         = config.ND_ARR_DTYPE if (self.bitset_type is np.ndarray) else None
        self.all_cwa_bitsets     = solver_utils.get_cwa_bitsets(self)
        self.convert_working_gs_to_cache_gs = solver_utils.get_convert_working_to_cache_gs_standard(
            self.bitset_type
        )
        ############################### PROGRESS WERK ########################################################
        progress_bars_dict = (
            config.N_MODE_PROGRESS_BARS_DICT if self.n_mode else config.S_MODE_PROGRESS_BARS_DICT
        )
        default_progress_bars = (
            config.N_MODE_DEFAULT_PROGRESS_BARS if self.n_mode else config.S_MODE_DEFAULT_PROGRESS_BARS
        )
        self.num_concurrent_tasks = progress_bars_dict.get(self.num_rcs, default_progress_bars)
        self.progress = None
        ############################### PROGRESS WERK ########################################################
        # expected cost is the expected cost to to solve the problem from the initial state.
        self.expected_cost                      = None # have not called solve() yet.
        self.seconds_to_solve                   = -1 # have not called solve() yet.
        self.size_of_evaluations_cache_in_bytes = -1 # have not called solve() yet.
        self.num_states                         = -1 # have not called solve() yet.
        self.num_begin_round_states             = -1 # have not called solve() yet.
        self.git_hash                           = None
        self.git_message                        = None
        self.sd = display.Solver_Displayer(self)

        self.fail_on_warn = fail_on_warn # used by tests to fail on warnings.
        self.consider_end_round_early = consider_end_round_early

        self.calculate_call_id = 0 # for debugging purposes
        self.calculate_mem_usage : bool = calculate_mem_usage
        self._heuristic_func            = self._get_mi_sort_key(heuristic_func_index)
        self.sd.set_heuristic_func_name()

    def _get_num_answers(self, cwa_set: working_cwa_set):
        # cwa_set representation_change
        # NOTE: when switch to Rust or C, instead of making a literal set of answers, consider
        #       making an array of booleans, where each slot corresponds to an answer index.
        #       or a bitset out of an array of 2 ints.
        cwas_i_ans_int = self.cwas_i_ans_int # hoist attribute lookup out of loop.
        return len(frozenset([cwas_i_ans_int[cwa_index] for cwa_index in cwa_set]))

    def _get_answer_proportion_gap(self, ans_index_list: list[int], total_combos):
        """
        Define the proportion of an answer in a game state to be the fraction of all the *combos* in a game state that have that answer. This function returns the difference between the answer with the highest proportion and the answer with the second highest proportion (or 1 if there is only 1 answer).
        """
        highest_amount = 0
        second_highest_amount = 0
        ans_to_num_arr = [0] * self.num_unique_answers
        for answer_index in ans_index_list:
            ans_to_num_arr[answer_index] += 1
            amount_of_answer = ans_to_num_arr[answer_index]
            if (amount_of_answer > highest_amount):
                highest_amount = amount_of_answer
            elif (amount_of_answer > second_highest_amount):
                second_highest_amount = amount_of_answer
        return ((highest_amount - second_highest_amount) / total_combos)

    def _get_answer_proportion_gap_and_num_answers(self, ans_index_list: list[int], total_combos):
        """
        Define the proportion of an answer in a game state to be the fraction of all the *combos* in a game state that have that answer. This function returns the difference between the answer with the highest proportion and the answer with the second highest proportion (or 1 if there is only 1 answer).
        """
        highest_amount = 0
        second_highest_amount = 0
        ans_to_num_arr = [0] * self.num_unique_answers
        for answer_index in ans_index_list:
            ans_to_num_arr[answer_index] += 1
            amount_of_answer = ans_to_num_arr[answer_index]
            if (amount_of_answer > highest_amount):
                highest_amount = amount_of_answer
            elif (amount_of_answer > second_highest_amount):
                second_highest_amount = amount_of_answer
        return (
            ((highest_amount - second_highest_amount) / total_combos),
            len(frozenset(ans_index_list)) # more efficient than sum(nonzero elts of ans_to_num_arr)
        )

    def _mi_sort_key_nothing(self, *args):
        return 0

    def _mi_sort_key_ac(self, p_tup, n_combos_F, n_combos_T, cwa_set_F, cwa_set_T):
        """
        Returns
        -------
        (# expected answers left, # expected combos left)
        """
        num_answers_false = self._get_num_answers(cwa_set_F)
        num_answers_true = self._get_num_answers(cwa_set_T)
        ac_false = (num_answers_false, n_combos_F)
        ac_true = (num_answers_true, n_combos_T)
        return solver_utils.calculate_expected_rq_wo_curr_move(p_tup, (ac_false, ac_true))

    def _mi_sort_key_ans_proportion_gap(self, p_tup, n_combos_F, n_combos_T, cwa_set_F, cwa_set_T):
        """
        Returns
        -------
        negative_expected_answer_proportion_gap (-1 is best, increasing to 0 is worse.)
        """
        ans_index_list_F = [self.cwas_i_ans_idx_int[i] for i in cwa_set_F]
        ans_index_list_T = [self.cwas_i_ans_idx_int[i] for i in cwa_set_T]
        ans_gap_F = self._get_answer_proportion_gap(ans_index_list_F, n_combos_F)
        ans_gap_T = self._get_answer_proportion_gap(ans_index_list_T, n_combos_T)
        expected_ans_gap = (p_tup[0] * ans_gap_F) + (p_tup[1] * ans_gap_T)
        return (-1 * expected_ans_gap)

    def _mi_sort_key_ans_gap_ac_combine(self, p_tup, n_combos_F, n_combos_T, cwa_set_F, cwa_set_T):
        ans_index_list_F = [self.cwas_i_ans_idx_int[i] for i in cwa_set_F]
        ans_index_list_T = [self.cwas_i_ans_idx_int[i] for i in cwa_set_T]
        (ans_gap_F, n_ans_F) = self._get_answer_proportion_gap_and_num_answers(ans_index_list_F, n_combos_F)
        (ans_gap_T, n_ans_T) = self._get_answer_proportion_gap_and_num_answers(ans_index_list_T, n_combos_T)
        neg_exp_ans_gap = -1 * ((p_tup[0] * ans_gap_F) + (p_tup[1] * ans_gap_T))
        ac_false = (n_ans_F, n_combos_F)
        ac_true = (n_ans_T, n_combos_T)
        expected_ac = solver_utils.calculate_expected_rq_wo_curr_move(p_tup, (ac_false, ac_true))
        return (neg_exp_ans_gap, expected_ac)

    def _get_mi_sort_key(self, heuristic_func_index):
        mi_sort_keys = [
            self._mi_sort_key_nothing,
            self._mi_sort_key_ac,
            self._mi_sort_key_ans_proportion_gap,
            self._mi_sort_key_ans_gap_ac_combine,
        ]
        return mi_sort_keys[heuristic_func_index]

    def one_answer_left(self, working_gs: Game_State):
        # cwa_set representation_change
        cwas_i_ans_idx_int = self.cwas_i_ans_idx_int # hoist out of loop
        iterator = iter(working_gs.cwa_set)
        zeroth_cwa_representation = next(iterator)
        zeroth_answer_idx = cwas_i_ans_idx_int[zeroth_cwa_representation]
        current_cwa_representation = next(iterator, None)
        while (current_cwa_representation is not None):
            if (cwas_i_ans_idx_int[current_cwa_representation] != zeroth_answer_idx):
                return False
            current_cwa_representation = next(iterator, None)
        return True

    @staticmethod
    def _get_needs_update(cache_result, desired_round_depth) -> bool:
        evdepth = cache_result[0]
        pruned = cache_result[1]
        return ((evdepth < desired_round_depth) or (pruned and (evdepth == desired_round_depth)))

    def _calc_sk_plus(self, p_tup, cache_gs_F, cache_gs_T):
        """
        Returns
        -------
        (sort_key, (cache_result_F, cache_result_T), lb_move)
        """
        result_F = self._evaluations_cache.get(cache_gs_F, self.never_seen_cache_res)
        result_T = self._evaluations_cache.get(cache_gs_T, self.never_seen_cache_res)
        lb_F = result_F[-1]
        lb_T = result_T[-1]
        # NOTE: if calculate upper bound and both evdepths are inf, then no need to calculate lower bound.
        lb_move = solver_utils.calculate_expected_rq_wo_curr_move(p_tup, (lb_F, lb_T))
        return (lb_move, (result_F, result_T), lb_move) # WARN: See "subject to change" comment if change

    # useless_queries = 0
    # useful_queries = 0
    def create_move_info(
            self,
            num_combos_currently,
            game_state: Game_State,
            num_queries_this_round,
            q_info: Query_Info,
            move,
            force_set_intersect: bool,
            gs_convert_args,
        ):
        """
        `num_queries_this_round`
            the number there *will* be after making this move.
        `force_set_intersect`
            if this is True, then this function will set intersect the q_info sets with the game state sets in order to determine which cwas are left in each case. (used in the filter_cache function, which does not update the qs_dict). If this is False, then it will only do the set intersect if game_state.proposal_used_this_round is not None. If it is None, it will just pull the cwa_sets straight from the qs dict, b/c the qs_dict was just updated at the beginning of the round.
        `gs_convert_args`
            The args (other than the working state itself) necessary to convert a working gs to a cache gs. Will be passed directly to self.convert_working_gs_to_cache_gs.
        WARN: could return None

        Returns # TODO: update the whole returns part once finalize
        -------
            move:
                i.e. (523, 0)

            working_gs_tuple:
                (wgs_false, wgs_true)

            cache_gs_tuple:
                (cgs_false, cgs_true)

            p_tuple:
                (p_false, p_true)

            sort_key:
                None if not begin-round state, otherwise TODO: fill in once finalize
        """
        # cwa_set representation_change
        # will need the function to intersect two sets as well as to see if a set is nonempty.
        # Doc comment 2
        begin_round = game_state.proposal_used_this_round is None
        if((not begin_round) or force_set_intersect):
            cwa_set_T = game_state.cwa_set & q_info.cwa_set_true
            # Doc comment 3
            cwa_set_len_T = len(cwa_set_T)
            if not ((0 < cwa_set_len_T) and (cwa_set_len_T < num_combos_currently)):
                return None # not a useful query
            cwa_set_F = game_state.cwa_set & q_info.cwa_set_false
        else:
            # if the game_state.proposal_used_this_round is None, then can pull the cwa_sets directly from the q_info, as they were just updated at the beginning of the round when filtering the query dict.
            cwa_set_T = q_info.cwa_set_true
            cwa_set_F = q_info.cwa_set_false
            cwa_set_len_T = len(cwa_set_T)

        # this is a useful query.
        # cwa_set representation_change Will need a function to get the length of a set.
        p_true = cwa_set_len_T / num_combos_currently
        p_false = 1 - p_true
        # p_false = len(cwa_set_if_false) / num_combos_currently
        p_tuple = (p_false, p_true)
        proposal_used_this_round = None if(num_queries_this_round == 0) else move[0]
        game_state_false = Game_State(num_queries_this_round, proposal_used_this_round, cwa_set_F)
        game_state_true = Game_State(num_queries_this_round, proposal_used_this_round, cwa_set_T)
        gs_tuple = (game_state_false, game_state_true)
        cache_gs_F = self.convert_working_gs_to_cache_gs(game_state_false, *gs_convert_args)
        cache_gs_T = self.convert_working_gs_to_cache_gs(game_state_true, *gs_convert_args)
        cache_gs_tuple = (cache_gs_F, cache_gs_T)
        if begin_round:
            # cwa_set_len_F = num_combos_currently - cwa_set_len_T # only used in calculating sort key
            # sort_key = self._heuristic_func(p_tuple, cwa_set_len_F, cwa_set_len_T, cwa_set_F, cwa_set_T)
            (sort_key, result_tup, lb) = self._calc_sk_plus(p_tuple, cache_gs_F, cache_gs_T)
        else:
            sort_key = None
            result_tup = self.double_none
            lb = None
        return (
            move,           # 0
            gs_tuple,       # 1
            cache_gs_tuple, # 2
            p_tuple,        # 3
            result_tup,     # 4
            sort_key,       # 5
            lb,             # 6
        )

    def get_and_apply_moves(
            self,
            game_state: Game_State,
            qs_dict: dict,
            vpt_NO_m,
            mplb_NO_m,
            desired_r_depth,
            force_set_intersect=False
        ):
        """
        Returns a list of move_infos (see create_move_info to see type of move_info).
        If be
        See create_move_info function docstring for what force_set_intersect does.
        """
        # calling len() to figure out num_combos_currently here so don't have to do it repeatedly inside loop
        # cwa_set representation_change Will have to implement a function to get length of set
        num_combos_currently = len(game_state.cwa_set)
        move_infos_MAY_update = []
        move_infos_NO_update = []
        moves_exist = False
        gs_convert_args = (self.all_cwa_bitsets,) # TODO: set this as a constant somewhere
        if(game_state.proposal_used_this_round is None):
            # Yield all proposals b/c it's a new round.
            next_num_queries = 1
            for (proposal, inner_dict) in qs_dict.items():
                for (verifier_to_query, q_info) in inner_dict.items():
                    move = (proposal, verifier_to_query)
                    move_info = self.create_move_info(
                        num_combos_currently,
                        game_state,
                        next_num_queries,
                        q_info,
                        move,
                        force_set_intersect,
                        gs_convert_args,
                    )
                    # TODO: get rid of the force_set_intersect argument and remove the not None check from this block only.
                    # see the Small Improvements section of your todo document for more info.
                    if(move_info is not None):
                        lb_move = move_info[6] # WARN: subject to change
                        if solver_utils.roughly_lt_2tup(lb_move, vpt_NO_m): # not pruned
                            (result_F, result_T) = move_info[4]
                            if (
                                self._get_needs_update(result_F, desired_r_depth)
                                or self._get_needs_update(result_T, desired_r_depth)
                                ):
                                move_infos_MAY_update.append(move_info)
                            else:
                                move_infos_NO_update.append(move_info)
                        else: # pruned
                            moves_exist = True
                            if solver_utils.roughly_lt_2tup(lb_move, mplb_NO_m):
                                mplb_NO_m = lb_move
            move_infos_MAY_update.sort(key = lambda mi: mi[5])
            moves_exist = moves_exist or bool(move_infos_MAY_update) or bool(move_infos_NO_update)
        else:
            # There is an existing proposal that you've used in this game state that you can use again without incurring a round cost.
            inner_dict_this_proposal = qs_dict.get(game_state.proposal_used_this_round)
            if (inner_dict_this_proposal is not None): # If this proposal still has potentially useful queries
                next_num_queries = (game_state.num_queries_this_round + 1) % 3
                for (verifier_to_query, q_info) in inner_dict_this_proposal.items():
                    move = (game_state.proposal_used_this_round, verifier_to_query)
                    move_info = self.create_move_info(
                        num_combos_currently,
                        game_state,
                        next_num_queries,
                        q_info,
                        move,
                        force_set_intersect,
                        gs_convert_args,
                    )
                    if(move_info is not None):
                        move_infos_MAY_update.append(move_info)
            moves_exist = bool(move_infos_MAY_update)
        return (
            moves_exist,
            mplb_NO_m,
            (
                move_infos_NO_update,
                move_infos_MAY_update
            )
        )

    def tasks_initialize(self, depth, move_infos: list):
        if(depth < self.num_concurrent_tasks):
            total = len(move_infos)
            task_id = self.depth_to_tasks_l[depth]
            self.progress.reset(task_id, total=total, visible=(total >= config.MIN_MOVES_TO_SHOW))

    def _update_tf_gs_evaluation(
        self,
        other_lb_component,
        p_this_gs,
        vpt_NO_m,
        qs_dict,
        wgs,
        cache_gs,
        curr_cache_result,
        depth,
        round_depth,
    ):
        vpt_this_state = solver_utils.divide_2tup_by_p(
            solver_utils.subtract_2tup(vpt_NO_m, other_lb_component),
            p_this_gs
        )
        # we know that either the evdepth < desired, OR the evdepth = desired and prev_cache_result pruned.
        return self._update_gs_evaluation(
            qs_dict           = qs_dict,
            wgs               = wgs,
            cache_gs          = cache_gs,
            curr_cache_result = curr_cache_result,
            vpt               = vpt_this_state,
            check_one_answer  = (curr_cache_result[-1] is self.double_zero),
            depth             = depth,
            round_depth       = round_depth,
        )

    def _update_gs_evaluation(
        self,
        qs_dict,
        wgs,
        cache_gs,
        curr_cache_result,
        vpt, # NOTE: This is NOT vpt_NO_m. Just vpt.
        check_one_answer,
        depth,
        round_depth,
    ):
        curr_cache_result_evdepth = curr_cache_result[0]
        curr_cache_result_pruned = curr_cache_result[1]
        while True:
            rd_to_evaluate_to = curr_cache_result_evdepth + (not curr_cache_result_pruned)
            (curr_cache_result, curr_calc_pruned) = self._calculate_best_move(
                qs_dict                   = qs_dict,
                game_state                = wgs,
                cache_game_state          = cache_gs,
                pre_existing_cache_result = curr_cache_result,
                vpt                       = vpt,
                check_one_answer          = check_one_answer,
                depth                     = depth + 1,
                round_depth               = rd_to_evaluate_to,
            )
            curr_cache_result_evdepth = curr_cache_result[0]
            curr_cache_result_pruned = curr_cache_result[1]
            if (
                curr_calc_pruned
                or ((curr_cache_result_evdepth == round_depth) and (not curr_cache_result_pruned))
                or (curr_cache_result_evdepth > round_depth)
                ):
                return (curr_cache_result, curr_calc_pruned)
            check_one_answer = False

    @staticmethod
    def _custom_chain(mi_NO_update, mi_MAY_update):
        """
        Yields
        ------
        (may_update: bool, mi)
        """
        for mi in mi_NO_update:
            yield (False, mi)
        for mi in mi_MAY_update:
            yield (True, mi)

    def _calculate_best_move(
            # WARN: changing these arguments will require changing the function _const_args_to_calc in this class, as well as the portion of iterative_deepen that updates the new args.
            self,
            qs_dict,
            game_state: Game_State,
            cache_game_state: Game_State,
            pre_existing_cache_result,
            vpt,
            check_one_answer: bool,
            depth,
            round_depth,
        ):
        """
        Assumes that the caller already has both a working game state and its cache game state on hand, has a pre-existing result, has checked that the pre-existing result's evdepth is low enough to warrant a further evaluation, and has set check_one_answer appropriately to avoid unnecessarily checking if the state has exactly one answer.

        Returns
        ------
        ((evdepth, cache_result_pruned, best_known_rq, optional curr_evdepth_LB_rq), calc_pruned)
        """
        # self.calculate_call_id += 1
        # call_id = self.calculate_call_id # save call_id for this call so future calls don't overwrite it

        is_begin_round_state = game_state.proposal_used_this_round is None
        search_best_rq = pre_existing_cache_result[2]
        if solver_utils.roughly_lt_2tup(search_best_rq, vpt):
            vpt = search_best_rq
        if check_one_answer:
            if self.one_answer_left(game_state):
                return self.end_game_calc_result
            assert (round_depth == 0)
            lower_bound = Solver.premade_lower_bounds[is_begin_round_state]
            if solver_utils.roughly_geq_2tup(lower_bound, vpt):
                cache_result = Solver.premade_lb_cache_results[is_begin_round_state]
                self._evaluations_cache[cache_game_state] = cache_result
                # TODO: see if it's faster to construct the below tuple, or look up a premade one.
                return (cache_result, True)

        assert (
            (
                ((pre_existing_cache_result[0] == (round_depth - 1)) and not pre_existing_cache_result[1])
                or ((pre_existing_cache_result[0] == round_depth) and pre_existing_cache_result[1])
            )
            and solver_utils.roughly_gt_2tup(vpt, pre_existing_cache_result[-1])
        ), f"\n{pre_existing_cache_result = }\n{round_depth = }"

        if is_begin_round_state:
            if (round_depth == 0):
                # Doc comment 1
                assert solver_utils.roughly_gt_2tup(vpt, self.double_one)\
                    # , f"\n{call_id = }"
                # TODO: profile memory and time effects of commenting out below line.
                self._evaluations_cache[cache_game_state] = self.round_depth_cutoff_cache
                return self.round_depth_cutoff_calc # refuse to search more rounds
            # original_qs_dict = qs_dict                                              # partition show
            qs_dict = solver_utils.full_filter(qs_dict, game_state.cwa_set)           # KEEP always
            # self.sd.show_partition_filtering(original_qs_dict, qs_dict, game_state) # partition show
            round_depth -= 1

        search_best_rq_NO_m = solver_utils.subtract_move_cost_from_rq(search_best_rq, is_begin_round_state)
        search_curr_evdepth_LB_rq_NO_m = self.start_search_cost
        mplb_NO_m = search_best_rq_NO_m # minimum pruned lower bound.
        beat_vertical_prune_threshold = False
        vpt_NO_m = solver_utils.subtract_move_cost_from_rq(vpt, is_begin_round_state)
        min_round_depth = inf
        evdepth_infinity = False
        best_move = None # NOTE: keep this, otherwise could reference best_move before definition.
        (
            moves_exist,
            mplb_NO_m,
            (
                mi_NO_update,
                mi_MAY_update,
            )
        ) = self.get_and_apply_moves(
            game_state,
            qs_dict,
            vpt_NO_m,
            mplb_NO_m,
            round_depth,
        )
        self.tasks_initialize(depth, mi_MAY_update)
        for (may_update, move_info) in self._custom_chain(mi_NO_update, mi_MAY_update):
            (
                move,
                (f_state_Wgs, t_state_Wgs),
                (f_state_Cgs, t_state_Cgs),
                p_tup,
                (f_result_cache, t_result_cache), # cache_result_tuple | (None, None)
                _, # sort_key (currently move lower bound)
                currnode_LB_rq_NO_m,
            ) = move_info
            (p_false, p_true) = p_tup
            if may_update:
                # WARN: still need to do this to prevent stale results.
                f_result_cache = self._evaluations_cache.get(f_state_Cgs, self.never_seen_cache_res)
                t_result_cache = self._evaluations_cache.get(t_state_Cgs, self.never_seen_cache_res)
                f_lower_bound = f_result_cache[-1]
                t_lower_bound = t_result_cache[-1]
                (
                    lb_component_F,
                    lb_component_T,
                    currnode_LB_rq_NO_m
                ) = solver_utils.get_expected_with_components(
                    p_tup, (f_lower_bound, t_lower_bound)
                )
            # else:
            #     # Not strictly necessary, but this will alert you to bugs arising from use of
            #     # either of these variables in the case where no need update.
            #     f_lower_bound = None
            #     t_lower_bound = None
            #     lb_component_F = None
            #     lb_component_T = None

            # what if only do this on may update?
            if solver_utils.roughly_geq_2tup(currnode_LB_rq_NO_m, vpt_NO_m):
                if solver_utils.roughly_gt_2tup(mplb_NO_m, currnode_LB_rq_NO_m):
                    mplb_NO_m = currnode_LB_rq_NO_m
                if depth < self.num_concurrent_tasks:
                    self.progress.update(self.depth_to_tasks_l[depth], advance=1)
                continue

            f_evdepth = f_result_cache[0]
            if may_update:
                f_cache_pruned = f_result_cache[1]
                false_needs_update = (
                    (f_evdepth < round_depth) or (f_cache_pruned and (f_evdepth == round_depth))
                )
                if false_needs_update:
                    (f_result_cache, calc_pruned) = self._update_tf_gs_evaluation(
                        other_lb_component= lb_component_T,
                        p_this_gs         = p_false,
                        vpt_NO_m          = vpt_NO_m,
                        qs_dict           = qs_dict,
                        wgs               = f_state_Wgs,
                        cache_gs          = f_state_Cgs,
                        curr_cache_result = f_result_cache,
                        depth             = depth,
                        round_depth       = round_depth,
                    )
                    f_lower_bound = f_result_cache[-1]
                    lb_component_F = solver_utils.mul_2tup_by_p(f_lower_bound, p_false)
                    if calc_pruned:
                        currnode_LB_rq_NO_m = (
                            lb_component_F[0] + lb_component_T[0], lb_component_F[1] + lb_component_T[1]
                        )
                        if solver_utils.roughly_gt_2tup(mplb_NO_m, currnode_LB_rq_NO_m):
                            mplb_NO_m = currnode_LB_rq_NO_m
                        if depth < self.num_concurrent_tasks:
                            self.progress.update(self.depth_to_tasks_l[depth], advance=1)
                        continue
                    f_evdepth = f_result_cache[0]

                t_evdepth = t_result_cache[0]
                t_cache_pruned = t_result_cache[1]
                true_needs_update = (
                    (t_evdepth < round_depth) or (t_cache_pruned and (t_evdepth == round_depth))
                )
                if true_needs_update:
                    (t_result_cache, calc_pruned) = self._update_tf_gs_evaluation(
                        other_lb_component= lb_component_F,
                        p_this_gs         = p_true,
                        vpt_NO_m          = vpt_NO_m,
                        qs_dict           = qs_dict,
                        wgs               = t_state_Wgs,
                        cache_gs          = t_state_Cgs,
                        curr_cache_result = t_result_cache,
                        depth             = depth,
                        round_depth       = round_depth,
                    )
                    t_lower_bound = t_result_cache[-1]
                    lb_component_T = solver_utils.mul_2tup_by_p(t_lower_bound, p_true)
                    if calc_pruned:
                        currnode_LB_rq_NO_m = (
                            lb_component_F[0] + lb_component_T[0], lb_component_F[1] + lb_component_T[1]
                        )
                        if solver_utils.roughly_gt_2tup(mplb_NO_m, currnode_LB_rq_NO_m):
                            mplb_NO_m = currnode_LB_rq_NO_m
                        if depth < self.num_concurrent_tasks:
                            self.progress.update(self.depth_to_tasks_l[depth], advance=1)
                        continue
                    t_evdepth = t_result_cache[0]
            else:
                false_needs_update = False
                true_needs_update = False
                t_evdepth = t_result_cache[0]

            beat_vertical_prune_threshold = True
            # moves that have been horizontally pruned (ruled out) should not affect the min_round_depth.
            if (f_evdepth < min_round_depth):
                min_round_depth = f_evdepth
            if (t_evdepth < min_round_depth):
                min_round_depth = t_evdepth

            if (true_needs_update or false_needs_update):
                currnode_LB_rq_NO_m = (
                    lb_component_F[0] + lb_component_T[0], lb_component_F[1] + lb_component_T[1]
                )

            # TODO: if not may need update, once move info has upper bound, don't calculate this
            if ((f_evdepth == inf) and (t_evdepth == inf)):
                currnode_best_known_rq_NO_m = currnode_LB_rq_NO_m
            else:
                currnode_best_known_rq_NO_m = self._cost_calculator(
                    p_tup, (f_result_cache[2], t_result_cache[2])
                )

            if solver_utils.roughly_lt_2tup(currnode_LB_rq_NO_m, search_curr_evdepth_LB_rq_NO_m):
                if (f_evdepth == t_evdepth):
                    answer_evdepth = f_evdepth
                    answer_cache_pruned = f_result_cache[1] or t_result_cache[1]
                elif (f_evdepth < t_evdepth):
                    answer_evdepth = f_evdepth
                    answer_cache_pruned = f_result_cache[1]
                else: # f_evdepth > t_evdepth
                    answer_evdepth = t_evdepth
                    answer_cache_pruned = t_result_cache[1]
                search_curr_evdepth_LB_rq_NO_m = currnode_LB_rq_NO_m

            if solver_utils.roughly_lt_2tup(currnode_best_known_rq_NO_m, search_best_rq_NO_m):
                search_best_rq_NO_m = currnode_best_known_rq_NO_m
                best_move = move
                if (currnode_best_known_rq_NO_m[0] == 0):
                    evdepth_infinity = True
                    assert (round_depth == 0), round_depth
                    if (currnode_best_known_rq_NO_m[1] == 0):
                        break
                if solver_utils.roughly_lt_2tup(search_best_rq_NO_m, vpt_NO_m):
                    vpt_NO_m = search_best_rq_NO_m

            if depth < self.num_concurrent_tasks:
                self.progress.update(self.depth_to_tasks_l[depth], advance=1)

        assert\
            (search_curr_evdepth_LB_rq_NO_m is self.start_search_cost)\
            or solver_utils.roughly_geq_2tup(search_best_rq_NO_m, search_curr_evdepth_LB_rq_NO_m)\
            ,f"\n{search_curr_evdepth_LB_rq_NO_m = }\n{search_best_rq_NO_m            = }\n{game_state = }\n{round_depth = }"
            # ,f"\n{call_id = }\n{search_curr_evdepth_LB_rq_NO_m = }\n{search_best_rq_NO_m            = }\n{game_state = }\n{round_depth = }"

        if not moves_exist:
            new_gs = Game_State(0, None, game_state.cwa_set)
            new_gs_cache_state = Game_State(0, None, cache_game_state.cwa_set)
            new_gs_cache_result = self._evaluations_cache.setdefault(
                new_gs_cache_state,
                self.cache_res_lb_double_1
            )
            new_gs_cache_lb = new_gs_cache_result[-1]
            if solver_utils.roughly_geq_2tup(new_gs_cache_lb, vpt):
                self._evaluations_cache[cache_game_state] = new_gs_cache_result
                return (new_gs_cache_result, True)
            new_gs_cache_pruned = new_gs_cache_result[1]
            new_gs_evdepth = new_gs_cache_result[0]
            new_gs_needs_update = (
                (new_gs_evdepth < round_depth)
                or (new_gs_cache_pruned and (new_gs_evdepth == round_depth))
            )
            if new_gs_needs_update:
                (cache_answer, calc_pruned) = self._update_gs_evaluation(
                    qs_dict           = qs_dict,
                    wgs               = new_gs,
                    cache_gs          = new_gs_cache_state,
                    curr_cache_result = new_gs_cache_result,
                    vpt               = vpt,
                    check_one_answer  = False,
                    depth             = depth,
                    round_depth       = round_depth,
                )
            else:
                cache_answer = new_gs_cache_result
                calc_pruned = False
            self._evaluations_cache[cache_game_state] = cache_answer
            return (cache_answer, calc_pruned)

        # have found at least one move.
        if beat_vertical_prune_threshold:
            search_best_rq = solver_utils.add_move_cost_to_rq(search_best_rq_NO_m, is_begin_round_state)
            search_curr_evdepth_LB_rq = solver_utils.add_move_cost_to_rq(
                search_curr_evdepth_LB_rq_NO_m,
                is_begin_round_state
            )
            if (
                evdepth_infinity
                # NOTE: if uncomment the lines updating search_curr_evdepth_LB_rq_NO_m when pruning a move, replace below comparison w/fp_eq_tup, since search_curr_evdepth_LB_rq_NO_m should never be > search_best_rq_NO_m.
                # TODO: try replacing the line below w/
                # search_curr_evdepth_LB_rq_NO_m is inf or roughly equal to search_best_rq_NO_m
                # assert that that condition is same as condition below, and time it.
                or solver_utils.roughly_geq_2tup(search_curr_evdepth_LB_rq_NO_m, search_best_rq_NO_m)
            ):
                evdepth = inf
                cache_answer = (evdepth, False, search_best_rq)
            else:
                evdepth = min_round_depth + is_begin_round_state
                assert (evdepth != inf)
                cache_pruned = answer_cache_pruned and (answer_evdepth == min_round_depth)
                cache_answer = (evdepth, cache_pruned, search_best_rq, search_curr_evdepth_LB_rq)
            self.best_move = best_move # NOTE: this can clobber best move in iterative deepening in filter

        else: # did not beat vertical_prune_threshold
            # if we didn't beat the vp threshold, then search_best_rq is what it was at the beginning
            # and the lower bound is at least vpt.
            assert not evdepth_infinity
            # TODO: consider asserting that mplb_NO_m is not greater than search_best_rq_NO_m,
            #       and it's not double inf.
            # if solver_utils.fp_eq_tup(mplb_NO_m, search_best_rq_NO_m):
            # WARN: if make any intervening assignments to either variable below, will have to switch
            #       back to comparing their values for equality.
            if (mplb_NO_m is search_best_rq_NO_m):
                evdepth = inf
                cache_answer = (evdepth, False, search_best_rq)
            else:
                evdepth = round_depth + is_begin_round_state
                mplb = solver_utils.add_move_cost_to_rq(mplb_NO_m, is_begin_round_state)
                cache_answer = (evdepth, True, search_best_rq, mplb)

        if (self.consider_end_round_early and (not (is_begin_round_state or evdepth_infinity))):
            # NOTE: Consider putting this block before the above if-else blocks.
            # TODO: if have beat the vp threshold, update the vpt value here before using it in the rest of
            #       this block by adding is_begin_round to vpt_NO_m w/solver_utils.add
            # TODO: set search_curr_evdepth_LB_rq to the correct value if necessary?
            if beat_vertical_prune_threshold:
                vpt = solver_utils.add_move_cost_to_rq(vpt_NO_m, False) # it is not a begin_round_state here.
            raise NotImplementedError("Not considering ere yet when using vertical pruning")
            saved_best_move = self.best_move # NOTE: this can save a clobbered best move
            new_round_early_working_gs = Game_State(
                num_queries_this_round=0,
                proposal_used_this_round=None,
                cwa_set=game_state.cwa_set
            )
            new_round_early_cache_gs = Game_State(
                num_queries_this_round=0,
                proposal_used_this_round=None,
                cwa_set=cache_game_state.cwa_set
            )
            end_round_early_result = self._evaluations_cache.setdefault(
                new_round_early_cache_gs,
                self.cache_res_lb_double_1
            )
            end_round_early_lower_bound_rq = end_round_early_result[-1]
            if solver_utils.roughly_geq_2tup(end_round_early_lower_bound_rq, search_best_rq):
                self._evaluations_cache[cache_game_state] = cache_answer
                return cache_answer
            end_round_early_result_evdepth = end_round_early_result[0]
            if (end_round_early_result_evdepth < round_depth):
                end_round_early_result = self._calculate_best_move(
                    qs_dict             = qs_dict,
                    game_state          = new_round_early_working_gs,
                    cache_game_state    = new_round_early_cache_gs,
                    pre_existing_cache_result = end_round_early_result,
                    check_one_answer    = False,
                    depth               = depth+1,
                    round_depth         = round_depth
                )
                end_round_early_result_evdepth = end_round_early_result[0]
                assert (end_round_early_result_evdepth >= round_depth)
                end_round_early_lower_bound_rq = end_round_early_result[-1]
                if solver_utils.roughly_geq_2tup(end_round_early_lower_bound_rq, search_best_rq):
                    self.best_move = saved_best_move # NOTE: can clobber self.best_move (again)
                    self._evaluations_cache[cache_game_state] = cache_answer
                    return cache_answer
            # have not been able to rule out end_round_early result based on
            # best known rq and early end lower bound rq.
            end_round_early_best_known_rq = end_round_early_result[1]
            if solver_utils.roughly_lt_2tup(end_round_early_lower_bound_rq, search_curr_evdepth_LB_rq):
                search_curr_evdepth_LB_rq = end_round_early_lower_bound_rq

            if solver_utils.roughly_lt_2tup(end_round_early_best_known_rq, search_best_rq):
                search_best_rq = end_round_early_best_known_rq # do NOT comment out.
                # uncomment function call to see states where end round early
                # despite having moves is better.
                # self.sd.display_end_round_early_benefit(solver_utils.roughly_geq_2tup(answer[-1], end_round_early_best_known_rq),game_state,answer,end_round_early_result,qs_dict)
            else:
                self.best_move = saved_best_move # NOTE: can clobber self.best_move

            if (
                (end_round_early_result_evdepth < evdepth)
                # end round early best known is so good that it eliminates regular moves' lower bound.
                or solver_utils.roughly_geq_2tup(cache_answer[-1], end_round_early_best_known_rq) # left terminal
            ):
                evdepth = end_round_early_result_evdepth

            # end_round_early_lower_bound_rq is not >= search_best_rq, b/c then we wouldn't be here.
            # if solver_utils.roughly_geq_2tup(search_curr_evdepth_LB_rq, search_best_rq): # right terminal
            if (evdepth == inf): # left terminal
                # assert solver_utils.roughly_geq_2tup(search_curr_evdepth_LB_rq, search_best_rq)
                cache_answer = (evdepth, search_best_rq) # left terminal
                # answer = (inf, search_best_rq) # right terminal
            else:
                cache_answer = (evdepth, search_best_rq, search_curr_evdepth_LB_rq)

        self._evaluations_cache[cache_game_state] = cache_answer
        return (cache_answer, not beat_vertical_prune_threshold)

    # Same for all solvers.
    def iterative_deepen(self, working_gs: Game_State, display):
        """
        Returns the cache result from evaluating `working_gs` to infinity. Also sets self.best_move.
        """
        if self.one_answer_left(working_gs):
            self.best_move = None
            return self.end_game_cache_result
        is_begin_round = working_gs.proposal_used_this_round is None
        evdepth = int(is_begin_round)
        (best_move, best_known_rq) = (None, self.start_search_cost)
        cache_result = self.cache_res_lb_double_1 if is_begin_round else self.never_seen_cache_res
        const_args = self._const_args_to_calc(working_gs)
        while (evdepth != inf):
            self.sd.handle_display_before_calc(evdepth, display)
            try:
                # remember that handle_state calls iterative deepen on non-begin round working_gs.
                (cache_result, calc_pruned) = self._calculate_best_move(
                    pre_existing_cache_result=cache_result,
                    vpt=cache_result[2],
                    round_depth=evdepth,
                    **const_args
                )
            finally:
                # finally block ensures progress.stop() is always called.
                self.sd.stop_display(display)
            # assert (not calc_pruned)
            evdepth = cache_result[0]
            result_best_rq = cache_result[2]
            evdepth_infinite = self._res_evdepth_infinite(cache_result)
            lower_bound = cache_result[-1]
            assert solver_utils.roughly_geq_2tup(best_known_rq, result_best_rq)
            if solver_utils.roughly_lt_2tup(result_best_rq, best_known_rq):
                assert (self.best_move is not None)
                (best_move, best_known_rq) = (self.best_move, result_best_rq)
            self.sd.handle_display_after_calc(evdepth, best_known_rq, evdepth_infinite, lower_bound, display)
            evdepth += 1
        self.best_move = best_move
        return cache_result

    def solve(self):
        """
        Sets up evaluations_cache with the evaluations of all necessary game states.
        """
        start = time.time()
        self._called_by_solve()
        print("Cleaning up evaluations dictionary . . .")
        filtered_cache = self._filter_cache()
        end = time.time()
        self.seconds_to_solve = int(end - start)
        original_cache = self._evaluations_cache
        self._evaluations_cache = filtered_cache
        self.expected_cost = self.get_move_mcost_gs_ncost_from_cache(
            self.initial_game_state,
            (Solver.double_zero_frac,) # 1-length tuple w/zero cost filtered (r,q) type Fraction, currently
        )[-1]
        if config.PRINT_POST_SOLVE_DEBUG_INFO:
            self._calc_post_solve_debug_info(original_cache, filtered_cache)
        self._final_printing(original_cache, filtered_cache)

    def _calc_post_solve_debug_info(self, original_cache, filtered_cache):
        print("\nCalculating post-solve debug information.\n")
        self.num_begin_round_states = self._get_num_begin_round_states(original_cache)
        self.num_states = self._get_total_states(original_cache)

    # May be overriden by other types of solvers.
    def _final_printing(self, original_cache: dict, filtered_cache: dict):
        """
        Print out all the info learned from solving a problem. At this point, solver.expected_cost has been set to the rq value. NOTE: Do not mutate `filtered_cache` or `original_cache`, or any fields of Solver, with the possible exception of self.size_of_evaluations_cache_in_bytes. Also do not rely on the value of self._evaluations_cache. Use the provided original_cache and filtered_cache instead.
        """
        show_debug = config.PRINT_POST_SOLVE_DEBUG_INFO
        show_ec_mem = self.calculate_mem_usage
        self.sd.non_capitulate_final_printing(show_debug, show_ec_mem, original_cache, filtered_cache)

    ############################### SAME FOR ALL SOLVERS ###############################
    def _get_best_move_and_ncost_from_cache(self, working_game_state: Game_State, default=(None, None)):
        """
        Given a working game state, return the best move, and the cost of the game_state, or default if the game state is not in the cache. This function helps get_move_mcost_gs_ncost_from_cache. Used on *post-filtered* caches.

        Returns
        -------
        (best_move, node_evaluation)
        """
        gs_in_cache = (
            self._easy_working_gs_to_cache_gs(working_game_state)
            if self.put_cache_gs_in_new_ev_cache
            else working_game_state
        )
        return self._evaluations_cache.get(gs_in_cache, default)
    def _validate_filtered_cache(self, filtered_cache, alternate_first_state=None):
        """
        Note: expects the cache to be filtered to have 2-tups as cost. So, *post-filtered* cache.
        """
        first_state = self.initial_game_state if (alternate_first_state is None) else alternate_first_state
        self._validate_fcache_helper(filtered_cache, first_state)
    def _validate_fcache_helper(self, fcache: dict, wgs: Game_State) -> tuple[Fraction, Fraction]:
        """
        Returns a 2 tup for cost (avg rounds, avg queries). Use on *post-filtered* caches that store 2-tups.
        """
        if self.one_answer_left(wgs):
            return Solver.double_zero_frac
        cache_gs = self._easy_working_gs_to_cache_gs(wgs) if self.put_cache_gs_in_new_ev_cache else wgs
        (best_move, purported_cost) = fcache[cache_gs] # cache_gs should always be in fcache at this point.
        (gs_false, gs_true) = self.apply_move_to_state(best_move, wgs)
        # cwa_set representation_change
        total_cwas = len(wgs.cwa_set)
        f_cwas = len(gs_false.cwa_set)
        t_cwas = len(gs_true.cwa_set)
        assert ((t_cwas + f_cwas) == total_cwas)
        gsf_prob = Fraction(f_cwas, total_cwas)
        gst_prob = Fraction(t_cwas, total_cwas)
        p_tup = (gsf_prob, gst_prob)
        fcost = self._validate_fcache_helper(fcache, gs_false)
        tcost = self._validate_fcache_helper(fcache, gs_true)
        cost_tup = (fcost, tcost)
        mcost = (int(Solver.does_move_cost_round(best_move, wgs)), 1)
        actual_cost = solver_utils.calculate_expected_cost(mcost, p_tup, cost_tup)
        self._validate_filter_compare_evals(purported_cost, actual_cost, wgs)
        fcache[cache_gs] = (best_move, actual_cost)
        assert (type(actual_cost[0]) is Fraction)
        assert (type(actual_cost[1]) is Fraction)
        return actual_cost
    def _validate_filter_compare_evals(self, old_eval, new_eval, wgs: Game_State):
        """
        Although this function may look similar to self._filter_compare_evals, this one is used on *post-filter* costs, unlike the previous one.

        Params
        -----

        old_eval: a cost
            The old cost. Guaranteed to not be None.

        new_eval: a cost.
            Guaranteed to not be None.

        wgs: working Game_State
        """
        if not solver_utils.fp_eq_tup(old_eval, new_eval):
            console.print("WARN!!", style=config.BIG_WARN)
            print("The new evaluation is not approximately equal to the old evaluation in validating cache!")
            console.print(f"old: {old_eval}\nnew: {new_eval}")
            assert not self.fail_on_warn # will fail if fail_on_warn is True.
            self._filter_cache_error_show(wgs, None, message="", end_program=False)
    @staticmethod
    def _strictly_better_evaluation(result_a, result_b):
        """
        Returns True if `result_a` is strictly better than `result_b`.
        """
        evdepth_a = result_a[0]
        evdepth_b = result_b[0]
        if (evdepth_a == evdepth_b):
            cache_pruned_a = result_a[1]
            cache_pruned_b = result_b[1]
            if (cache_pruned_b and (not cache_pruned_a)):
                return True
            # either both cache pruned false, both true, or a=true/b=false
            if (cache_pruned_b and cache_pruned_a):
                return solver_utils.roughly_gt_2tup(result_a[-1], result_b[-1])
            # either both cache pruned false or a=true/b=false
            return False
        # evdepth_a != evdepth_b
        return (evdepth_a > evdepth_b)
    @staticmethod
    def _lb_and_ub_eq_or_better(result_a, result_b):
        a_lb = result_a[-1]
        b_lb = result_b[-1]

        a_ub = result_a[2]
        b_ub = result_b[2]
        return (solver_utils.roughly_geq_2tup(a_lb, b_lb) and solver_utils.roughly_geq_2tup(b_ub, a_ub))

    def get_move_mcost_gs_ncost_from_cache(self, working_game_state: Game_State, default=None):
        """
        Given a working game state, return the best move, the cost of the best move, the resulting (gs_false, gs_true) tuple, and the cost of the game_state, or default if the game state is not in the cache. This function makes it so that solvers can easily change what they put in the evaluations cache for their own purposes, without necessitating changes to controller.py or display.py. Applies to *post-filtered* caches.

        Returns
        -------
        (best_move, best_move_cost, gs_tuple, node_evaluation)
        """
        (best_move, node_evaluation) = self._get_best_move_and_ncost_from_cache(working_game_state)
        if node_evaluation is None:
            return default
        best_mcost = ((Solver.does_move_cost_round(best_move, working_game_state)), 1)
        gs_tuple = self.apply_move_to_state(best_move, working_game_state)
        constructed_answer = (best_move, best_mcost, gs_tuple, node_evaluation)
        return constructed_answer
    def apply_move_to_state(self, move, gs: Game_State) -> tuple[Game_State, Game_State]:
        """ WARN: Do not use this for anything performance sensitive. Return (gs_false, gs_true). Note: these are working states this function is dealing with."""
        (proposal, v_index) = move
        (q_info_true, q_info_false) = self.qs_dict[proposal][v_index]
        (cwa_set_false, cwa_set_true) = (
            self.intersect_gscwa_qinfocwa(gs.cwa_set, q_info_false),
            self.intersect_gscwa_qinfocwa(gs.cwa_set, q_info_true)
        )
        num_queries_this_round = (
            1 if Solver.does_move_cost_round(move, gs) else (
                (gs.num_queries_this_round + 1) % 3
            )
        )
        proposal_used_this_round = (None if(num_queries_this_round == 0) else proposal)
        gs_false = Game_State(
            num_queries_this_round=num_queries_this_round,
            proposal_used_this_round=proposal_used_this_round,
            cwa_set=cwa_set_false
        )
        gs_true = Game_State(
            num_queries_this_round=num_queries_this_round,
            proposal_used_this_round=proposal_used_this_round,
            cwa_set=cwa_set_true
        )
        return (gs_false, gs_true)
    @staticmethod
    def does_move_cost_round(move, gs: Game_State) -> bool:
        proposal = move[0]
        # if num_queries_this_round is 0, then gs.proposal_used.. should be None
        return(gs.proposal_used_this_round != proposal)
    def get_num_combos(self):
        """ Get the total number of cwas, (including nightmare rearranging). """
        return len(self.full_cwas_list)
    def default_cwa_sort_key(self, full_cwa):
        """
        Sort by answer, then by the unique_ids of the combo.
        """
        (c, p, a) = (full_cwa[0], full_cwa[1], full_cwa[-1])
        unique_id_in_c_tup = tuple([r.unique_id for r in c])
        if(self.n_mode):
            return((a, unique_id_in_c_tup, p))
        # not nightmare mode
        return( (a, unique_id_in_c_tup) )
    def full_cwa_list_from_cwa_set(self, working_cwa_set):
        # cwa_set representation_change
        """
        Given a working_cwa_set, return a list of the complete cwas in it. They are sorted in a consistent order.
        """
        full_cwa_list = [self.full_cwas_list[cwa_index] for cwa_index in working_cwa_set]
        # sort the list in a consistent way so that printouts when debugging are consistent.
        full_cwa_list.sort(key=self.default_cwa_sort_key)
        return(full_cwa_list)
    def full_cwa_list_from_game_state(self, working_gs: Game_State):
        """ A convenience function for getting the full cwa list directly from a working game state """
        return(self.full_cwa_list_from_cwa_set(working_gs.cwa_set))
    def intersect_gscwa_qinfocwa(self, gs_cwa_set, q_info_cwa_set):
        """
        Given a working cwa_set from a game state (as opposed to a cache cwa_set) and a cwa_set from a q_info (either True or False), return a working cwa_set that could be used to construct the working game state that results from using the query info on the gs_cwa_set.

        Parameters
        ----------
        gs_cwa_set
            The working cwa_set that came from a game_state (not the cache cwa_set).

        q_info_cwa_set
            The cwa set from a query info

        Returns
        -------
        A cwa_set that could be used to construct another working game state.
        """
        # working cwa_set representation_change
        return(gs_cwa_set & q_info_cwa_set)
    def print_cache_by_size(self):
        #NOTE cache_gs: reconsider this function entirely in light of cache bitsets.
        for gs in self._evaluations_cache:
            break
        if type(gs.cwa_set) is not frozenset:
            console.print(
                f"print_cache_by_size not implemented for cache cwa sets of type {type(gs.cwa_set)}. Skipping."
            )
            return
        console.rule()
        console.print(f"\nNumber of game states in evaluations cache by size:", justify="center")
        l = [0] * (len(self.full_cwas_list))
        for gs in self._evaluations_cache:
            l[len(gs.cwa_set) - 1] += 1
        for (size, num) in enumerate(l, start=1):
            console.print(f"{size:>{4},}: {num:>{len(f'{max(l):,}')},}", justify="center")
        console.rule()
    def print_eval_cache_stats(self):
        """ Prints the number of cwa_sets in the evaluations cache that are duplicated and wasting memory. """
        from pympler.asizeof import asizeof # only import this if using it.
        cache_cwa_sets = dict()
        cache_gs_with_same_cwas = dict()
        unnecesary_duplicated_cwa_sets = 0
        wasted_memory = 0
        duplicates_with_same_identity = 0
        for game_state in self._evaluations_cache:
            game_state: Game_State
            if(game_state.cwa_set in cache_cwa_sets):
                previously_seen_list = cache_cwa_sets[game_state.cwa_set]
                cache_gs_with_same_cwas[game_state.cwa_set].append(game_state)
                for previously_seen_item in previously_seen_list:
                    if(previously_seen_item is game_state.cwa_set):
                        duplicates_with_same_identity += 1
                        break
                else:
                    unnecesary_duplicated_cwa_sets += 1
                    previously_seen_list.append(game_state.cwa_set)
                    wasted_memory += asizeof(game_state.cwa_set)
            else:
                cache_cwa_sets[game_state.cwa_set] = [game_state.cwa_set]
                cache_gs_with_same_cwas[game_state.cwa_set] = [game_state]
        list_dups = []
        for previously_seen_list in cache_cwa_sets.values():
            list_dups += previously_seen_list
        console.print(f"Number of unnecessary duplicates          : {unnecesary_duplicated_cwa_sets:,}")
        console.print(f"Number of bytes they waste                : {wasted_memory:,}")
        console.print(f"Alternate number of bytes they waste      : {asizeof(list_dups) - asizeof([None] * len(list_dups)):,}")
        console.print(f"duplicates with same identity             : {duplicates_with_same_identity:,}")
    ############################### SAME FOR ALL SOLVERS ###############################

    ############################### SAME FOR NIGHTMARE AND STANDARD ###############################
    def _called_by_solve(self):
        self.iterative_deepen(self.initial_game_state, display=True)

    def _get_og_cost_from_state_and_move(self, working_gs: Game_State, move):
        """
        Given a working game state and a move, return a 2-tup of (avg round cost, avg query cost) of solving the state if you have to start with making the given move.

        Returns
        -------
        (round cost, query cost)
        """
        # cwa_set representation_change (change method to calculate length)
        mcost = (int(Solver.does_move_cost_round(move, working_gs)), 1)
        (false_gs, true_gs) = self.apply_move_to_state(move, working_gs)
        p_false = len(false_gs.cwa_set) / len(working_gs.cwa_set)
        p_true = len(true_gs.cwa_set) / len(working_gs.cwa_set)
        p_tup = (p_false, p_true)
        false_cost = self.iterative_deepen(false_gs, display=False)
        true_cost = self.iterative_deepen(true_gs, display=False)
        false_cost_og = self.new_res_to_og_res(false_cost)
        true_cost_og = self.new_res_to_og_res(true_cost)
        og_cost = solver_utils.calculate_expected_cost(mcost, p_tup, (false_cost_og, true_cost_og))
        return og_cost

    def _filter_cache(self, alternate_first_move=None, alternate_first_state=None):
        """
        Return a new cache that *only* contains the information needed to play the problem perfectly i.e. `cache[state] = (best_move, (avg_rounds, avg_queries))`. Useful because pickling is very slow. The current evaluations cache does not contain best moves, only cache states and their evaluations. Therefore, this filter cache will reconstruct the best moves from the evaluations.
        WARN: using an alternate first state will change self.initial_game_state. If want to restore it later, be sure to save and restore. TODO: implement using an alternate_first_state without modifying any fields of self. Will need to go into print_best_move_tree and display_best_move_tree and make sure they're not modifying solver or relying on self.initial_game_state or any non-public fields of solver.
        """
        filtered_cache = dict()
        if alternate_first_state is not None:
            self.initial_game_state = alternate_first_state
        if not alternate_first_move:
            stack : list[Game_State] = [self.initial_game_state]
        else:
            # NOTE: self.initial_game_state may now be a different state.
            (gsf, gst) = self.apply_move_to_state(alternate_first_move, self.initial_game_state)
            stack : list[Game_State] = [gsf, gst]
            og_cost = self._get_og_cost_from_state_and_move(self.initial_game_state, alternate_first_move)
            gs_to_put_in_cache = (
                self._easy_working_gs_to_cache_gs(self.initial_game_state)
                if self.put_cache_gs_in_new_ev_cache
                else self.initial_game_state
            )
            filtered_cache[gs_to_put_in_cache] = (alternate_first_move, og_cost)
        while stack:
            curr_working_gs = stack.pop()
            curr_cache_gs = self._easy_working_gs_to_cache_gs(curr_working_gs)
            gs_to_put_in_cache = curr_cache_gs if self.put_cache_gs_in_new_ev_cache else curr_working_gs
            if(
                (gs_to_put_in_cache in filtered_cache) or
                self.one_answer_left(curr_working_gs)
            ):
                continue
            self._handle_state(curr_working_gs, curr_cache_gs, gs_to_put_in_cache, stack, filtered_cache)
        self._validate_filtered_cache(filtered_cache, alternate_first_state=alternate_first_state)
        return filtered_cache

    def _handle_state(self, curr_working_gs, curr_cache_gs, gs_to_put_in_cache, stack, new_ev_cache):
        moves_exist = self.exist_moves(curr_working_gs)
        if (
            self.consider_end_round_early
            and (curr_working_gs.proposal_used_this_round is not None)
            and moves_exist
        ):
            new_round_early_cache_gs = Game_State(
                proposal_used_this_round=None,
                num_queries_this_round=0,
                cwa_set=curr_cache_gs.cwa_set
            )
            self._handle_delete_eval(curr_working_gs, new_round_early_cache_gs, warn=False)
        if not moves_exist:
            self._handle_delete_eval(curr_working_gs, curr_cache_gs)
            curr_cache_gs = Game_State(
                proposal_used_this_round=None,
                num_queries_this_round=0,
                cwa_set=curr_cache_gs.cwa_set
            )
        self._handle_state_helper(curr_working_gs, curr_cache_gs, gs_to_put_in_cache, stack, new_ev_cache)

    def _handle_state_helper(self, curr_working_gs, curr_cache_gs, gs_to_put_in_cache, stack, new_ev_cache):
        """
        Safely deletes evaluation of `curr_cache_gs` from the cache, then evaluates `curr_working_gs`. Calls _filter_compare_evals on the pre-existing result of `curr_cache_gs` and the evaluation of `curr_working_gs`. Then updates the `new_ev_cache` with `gs_to_put_in_cache` as key, and also updates the `stack`.
        """
        prev_eval = self._handle_delete_eval(curr_working_gs, curr_cache_gs)
        current_gs_eval = self.iterative_deepen(curr_working_gs, display=False)
        self._filter_compare_evals(prev_eval, current_gs_eval, curr_working_gs, curr_cache_gs)
        assert (self.best_move is not None)
        new_ev_cache[gs_to_put_in_cache] = (self.best_move, self.new_res_to_og_res(current_gs_eval))
        (gs_false, gs_true) = self.apply_move_to_state(self.best_move, curr_working_gs)
        stack.append(gs_false)
        stack.append(gs_true)

    def _filter_compare_evals(self, old_eval, new_eval, wgs: Game_State, cgs: Game_State):
        """
        Used on *pre-filter* costs.

        Params
        -----

        old_eval: a cost
            The old cost. May be None.

        new_eval: a cost.
            Guaranteed to not be None.

        wgs: working Game_State

        cgs: cache Game_State
        """
        # NOTE: If start using an LRU cache, then change this function to ignore non-begin-round states entirely.
        if (old_eval is None):
            return
        old_rq = old_eval[2]
        new_rq = new_eval[2]

        if not self._res_evdepth_infinite(old_eval) and self._res_evdepth_infinite(new_eval):
            console.print("WARN!!", style=config.BIG_WARN)
            print("Filter cache is encountering evdepths that are *not* infinity!")
            console.print(f"old: {old_eval}\nnew: {new_eval}")
            assert not self.fail_on_warn
            self._filter_cache_error_show(wgs, cgs, message="", end_program=False)

        if not solver_utils.fp_eq_tup(old_rq, new_rq):
            console.print("WARN!!", style=config.BIG_WARN)
            assert not self.fail_on_warn
            print(
                "The new evaluation is not roughly equal to the old evaluation"
            )
            console.print(f"old: {old_eval}\nnew: {new_eval}")

    def _filter_cache_error_show(self, working_gs, cache_gs, message, end_program=False):
        console.print(message)
        self.sd.print_game_state(working_gs, "Working Game State")
        try:
            if cache_gs is not None:
                self.sd.print_cache_game_state(cache_gs, title="Cache Game State")
        except Exception:
            pass
        print(working_gs)
        print(cache_gs)
        if end_program:
            console.print("Exiting.", style=config.BIG_WARN)
            exit()

    def get_info_to_save(self):
        return Info_To_Save(
            problem                = self.problem,
            evaluations_cache      = self._evaluations_cache,
            expected_cost          = self.expected_cost,
            seconds_to_solve       = self.seconds_to_solve,
            num_states             = self.num_states,
            num_begin_round_states = self.num_begin_round_states,
            git_hash               = git.Repo(search_parent_directories=True).head.object.hexsha,
            git_message            = git.Repo(search_parent_directories=True).head.object.message,
            size_of_evaluations_cache_in_bytes = self.size_of_evaluations_cache_in_bytes
        )

    def set_saved_info(self, info: Info_To_Save):
        assert (self.problem == info.problem)
        self._evaluations_cache     = info.evaluations_cache
        self.expected_cost          = info.expected_cost
        self.seconds_to_solve       = info.seconds_to_solve
        self.num_states             = info.num_states
        self.num_begin_round_states = info.num_begin_round_states
        self.git_hash               = info.git_hash
        self.git_message            = info.git_message
        self.size_of_evaluations_cache_in_bytes = info.size_of_evaluations_cache_in_bytes

    ############################### SAME FOR NIGHTMARE AND STANDARD ###############################

    ######################### MAY BE DIFFERENT B/T NIGHTMARE AND STANDARD #########################
    def _const_args_to_calc(self, working_gs: Game_State) -> dict[str: object]:
        """
        Return a dictionary containing the arguments to self._calculate_best_move that remain constant when iterative deepening on `working_gs`.
        """
        cache_state = self._easy_working_gs_to_cache_gs(working_gs)
        return {
            "qs_dict"          : self.qs_dict,
            "game_state"       : working_gs,
            "cache_game_state" : cache_state,
            "check_one_answer" : False,
            "depth"            : 0,
        }
    def _easy_working_gs_to_cache_gs(self, working_game_state: Game_State):
        """
        A convenience function for converting a `working_game_state` to a cache_game_state (no permutation info needed). This is used by filter_cache.
        """
        return self.convert_working_gs_to_cache_gs(working_game_state, self.all_cwa_bitsets)
    def _easy_get_list_move_infos(self, working_gs:Game_State):
        raise NotImplementedError(
            "Haven't updated this to work with the new get_and_apply_moves function yet."
        )
        return list(self.get_and_apply_moves(working_gs, self.qs_dict, force_set_intersect=True))
    def _handle_delete_eval(self, working_gs: Game_State, cache_gs: Game_State, warn=True):
        """
        Deletes the evaluation of the cache_gs from the cache if it is in the cache and returns the result. Displays warning messages as appropriate.
        """
        if cache_gs in self._evaluations_cache:
            result = self._evaluations_cache[cache_gs]
            del self._evaluations_cache[cache_gs]
            return result
        # not in cache:
        if warn:
            console.print("WARN!!", style=config.BIG_WARN)
            message = (
                "The following game state was expected to be on the path of the best game tree, but it is not present in the evaluations_cache."
            )
            assert not self.fail_on_warn
            self._filter_cache_error_show(working_gs, cache_gs, message, end_program=False)
        return None
    def _res_evdepth_infinite(self, new_result) -> bool:
        """
        Given a cache result *before* filtering, return a boolean indicating whether it has infinite evdepth, along with some error-checking.
        """
        if (new_result[0] == inf):
            # NOTE: will need to change this if change cache result format.
            assert ((len(new_result) == 3) and not new_result[1])
            return True
        assert ((len(new_result) == 4) and solver_utils.roughly_gt_2tup(new_result[2], new_result[3]))
        return False
    def _get_num_begin_round_states(self, original_cache: dict):
        """
        Returns the number of begin-round states stored in given *pre-filter* cache. Not for capitulate solvers.
        """
        return sum((gs.proposal_used_this_round is None) for gs in original_cache)
    def _get_total_states(self, original_cache: dict):
        """
        Returns the total number of states stored in given *pre-filter* cache. Not for capitulate solvers.
        """
        return len(original_cache)

    def calculate_evcache_size(self, original_cache: dict):
        """
        Calculate the memory usage of original_cache and set self.size_of_evaluations_cache_in_bytes accordingly.
        """
        print("Calculating evaluations cache memory usage . . .")
        console.print(
            display.INFO_NOTE_TEXT,
            "This may take a lot of time. If this is taking too long, press ctrl-c to stop it.\n",
        )
        # from pympler.asizeof import asizeof # only import this if printing post solve debug info.
        import psutil
        try:
            # WARN: The line below itself uses up a lot of memory and time.
            # self.size_of_evaluations_cache_in_bytes = asizeof(original_cache)
            self.size_of_evaluations_cache_in_bytes = psutil.Process().memory_full_info().uss
        except KeyboardInterrupt:
            print("\nDiscontinuing calculating evaluations cache memory usage.\n")
            self.size_of_evaluations_cache_in_bytes = -1

    def new_res_to_og_res(self, new_cache_result):
        """
        Converts a cost tuple as stored in solver._evaluations_cache before any processing into an (avg_rounds, avg_queries) cost tuple.
        """
        # evdepth = new_cache_result[0]
        (r, q) = new_cache_result[2]
        if not self._res_evdepth_infinite(new_cache_result):
            console.print("O NOES from new_res_to_og_res!", style=config.BIG_WARN)
            # NOTE: the above warning is only b/c the only place this function is currently used is in filtering the cache, where it's expected that all results put into the filtered cache will be to evdepth infinity. If you start using this in places other than filtering the cache, will have to change this warning.
        return (r, q)

    def exist_moves(self, curr_working_gs):
        """
        Return True if there are any potentially useful moves to be made in this state with the current proposal_used_this_round. If said proposal is None, return True if there are useful moves to be made this round using any proposal.
        """
        # TODO: make a version of this function which does not rely on get_and_apply_moves or on
        #       create_move_info. See doc section "Small Improvements" item "exist_moves".
        (moves_exist, _, _) = self.get_and_apply_moves(
            curr_working_gs,
            self.qs_dict,
            self.double_zero,
            self.double_zero,
            -1,
            force_set_intersect=True
        )
        return moves_exist