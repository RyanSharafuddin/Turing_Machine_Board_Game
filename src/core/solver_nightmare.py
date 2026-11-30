import numpy as np
from .solver import *

class Solver_Nightmare(Solver):
    __slots__ = (
        "num_possible_rules",
        "int_verifier_bit_mask",
        "shift_amounts",
        "calc_min_vs_list",
    )
    def __init__(
        self,
        problem: Problem,
        fail_on_warn=False,
        consider_end_round_early=config.CONSIDER_END_ROUND_EARLY,
        calculate_mem_usage=config.CALCULATE_EVCACHE_MEM_USAGE,
        heuristic_func_index=config.NIGHTMARE_HEURISTIC,
    ):
        Solver.__init__(
            self,
            problem,
            fail_on_warn=fail_on_warn,
            consider_end_round_early=consider_end_round_early,
            calculate_mem_usage=calculate_mem_usage,
            heuristic_func_index=heuristic_func_index
        )
        self.put_cache_gs_in_new_ev_cache = False
        if not self.full_cwas_list: # invalid problem with no solutions
            return
        self.num_possible_rules = len(self.possible_rules_by_verifier[0])
        self.int_verifier_bit_mask = (1 << self.num_possible_rules) - 1
        self.shift_amounts = [v_index * self.num_possible_rules for v_index in range(self.num_rcs)]
        self.convert_working_gs_to_cache_gs = solver_utils.get_convert_working_to_cache_gs_nightmare(
            self.bitset_type
        )
        self.calc_min_vs_list = solver_utils.get_calc_min_vs_list(self.bitset_type)

    def _validate_move_info_list(self, move_info_list, gs):
        """
        Validates that all move_infos in the `move_info_list` are not None and are correct (i.e., the gs_tup that results from applying the move in a move_info on `gs` agrees with the gs_tup in the move_info). Only for use in _test_equivalence.
        """
        for mi in move_info_list:
            assert (mi is not None)
            (move, cost, gs_tup, p_tup) = mi
            assert (gs_tup == self.apply_move_to_state(move, gs))

    def _min_v_sets_by_proposal(self, move_list, min_vs_l: list[set[int]]) -> dict:
        """
        Given a list of minimal vs sets (`min_vs_l`) and a list of moves, return a dictionary where the keys are the proposals of each move, and d[proposal] = an integer representing which v_set indexes were covered by the moves in move_list. Only for use in _test_equivalence.
        """
        d = dict()
        for (proposal, verifier) in move_list:
            v_sets_covered_int = d.get(proposal, 0)
            for (v_set_index, v_set) in enumerate(min_vs_l):
                if (verifier not in v_set):
                    continue
                # verifier is in v_set
                v_sets_covered_int |= (1 << v_set_index)
                break
            else: # the inner for loop was not broken out of.
                raise ValueError(f"The min vs list doesn't contain a set which contains verifier {verifier}!")
            d[proposal] = v_sets_covered_int
        return d

    def _test_equivalence(self, move_func_1, move_func_2, gs, qs_dict, min_vs_l):
        """
        Not for use in 'production'. A function to test whether 2 different move_generator functions both cover the min_vs_list on the game state gs in the same way.
        """
        move_info_lists = [list(move_func(gs, qs_dict, min_vs_l)) for move_func in (move_func_1, move_func_2)]
        for mi_list in move_info_lists:
            self._validate_move_info_list(mi_list, gs)
        move_lists = [[move_info[0] for move_info in move_info_list] for move_info_list in move_info_lists]
        if (set(move_lists[0]) != set(move_lists[1])):
            print(
                "Heyy, the move_funcs returned a different set of moves! This is fine, but breakpoint here and inspect with debugging to learn more."
            )
            exit()
        resultant_ds = [self._min_v_sets_by_proposal(ml, min_vs_l) for ml in move_lists]
        assert (resultant_ds[0] == resultant_ds[1])

    def get_and_apply_moves(
        self,
        game_state: Game_State,
        qs_dict: dict[int:dict[int:Query_Info]],
        minimal_vs_list: list[int],
        working_cwa_set_convert_cache,
        vpt_NO_m,
        mplb_NO_m,
        desired_r_depth,
        force_set_intersect=False
    ):
        # cwa_set representation_change Will have to implement a function to get length of set
        num_combos_currently = len(game_state.cwa_set)
        move_infos_MAY_update = []
        move_infos_NO_update = []
        moves_exist = False
        gs_convert_args = (self, working_cwa_set_convert_cache)
        if game_state.proposal_used_this_round is None:
            next_num_queries = 1
            for (proposal, inner_dict) in qs_dict.items():
                for v_set in minimal_vs_list:
                    # hit the v_set or exhaust it. MUST hit or exhaust.
                    verifier_index = 0
                    while v_set:
                        if (v_set & 1):
                            corresponding_q_info = inner_dict.get(verifier_index)
                            if corresponding_q_info is not None:
                                # verifier_index is in inner dict
                                move = (proposal, verifier_index)
                                move_info = self.create_move_info(
                                    num_combos_currently,
                                    game_state,
                                    next_num_queries,
                                    corresponding_q_info,
                                    move,
                                    force_set_intersect,
                                    gs_convert_args,
                                )
                                # TODO: get rid of the force_set_intersect argument and remove the not None check from this block only.
                                # see the Small Improvements section of your todo document for more info.
                                if move_info is not None:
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
                                break # break outside if is okay b/c min_vs_list updated every begin-round state.
                        v_set >>= 1
                        verifier_index += 1
            move_infos_MAY_update.sort(key = lambda mi: mi[5])
            moves_exist = moves_exist or bool(move_infos_MAY_update) or bool(move_infos_NO_update)
        else:
            next_num_queries = (game_state.num_queries_this_round + 1) % 3
            inner_dict_this_proposal = qs_dict.get(game_state.proposal_used_this_round)
            if inner_dict_this_proposal is None:
                return move_infos_MAY_update # returning empty move_infos list b/c no moves
            for v_set in minimal_vs_list:
                # hit or exhaust v_set
                verifier_index = 0
                while v_set:
                    if (v_set & 1):
                        # verifier_index is in v_set
                        corresponding_q_info = inner_dict_this_proposal.get(verifier_index)
                        if corresponding_q_info is not None:
                            move = (game_state.proposal_used_this_round, verifier_index)
                            move_info = self.create_move_info(
                                num_combos_currently,
                                game_state,
                                next_num_queries,
                                corresponding_q_info,
                                move,
                                force_set_intersect,
                                gs_convert_args,
                            )
                            if move_info is not None:
                                move_infos_MAY_update.append(move_info)
                                break # Once (if) start updating minimal_vs_list on *every* call, can break outside of this if statement.
                    v_set >>= 1
                    verifier_index += 1
            moves_exist = bool(move_infos_MAY_update)
        return (
            moves_exist,
            mplb_NO_m,
            (
                move_infos_NO_update,
                move_infos_MAY_update
            )
        )

    def _convert_wgs_to_cache_gs_NO_reorder(self, working_game_state):
        """
        Given a working game_state, convert it into a cache game state WITHOUT reordering it into canonical form. Only for use to aid in debugging.
        """
        cache_state_without_reordering_func = (
            solver_utils._convert_working_gs_to_cache_gs_standard_int if self.bitset_type is int else
            solver_utils._convert_working_gs_to_cache_gs_standard_nparray
        )
        cache_state_without_reordering = cache_state_without_reordering_func(
            working_game_state,
            self.all_cwa_bitsets
        )
        return cache_state_without_reordering

    def _print_canonical_form_info(self, game_state, cache_game_state, max_num_forms):
        if ('num_forms' not in globals()):
            global num_forms
            num_forms = 0
        else:
            num_forms += 1
        if not(num_forms < max_num_forms):
            return
        console.rule()
        cache_state_without_reordering = self._convert_wgs_to_cache_gs_NO_reorder(game_state)
        permutation = solver_utils.get_permutation(self, game_state)
        rearranged_colors = [config.VERIFIER_COLORS[num] for num in permutation]
        if not np.array_equal(np.array([i for i in range(self.num_rcs)]), permutation):
            form_equal_string = ("Canonical form [red]not[/red] equal!")
        else:
            form_equal_string = ("Canonical form [green]is[/green] equal!")
        console.print(f"Table # {num_forms + 1:,}. {form_equal_string}\n", justify="center")
        self.sd.print_cache_game_state(
            cache_state_without_reordering,
            "Original",
            config.VERIFIER_COLORS
        )
        print()
        self.sd.print_cache_game_state(
            cache_game_state,
            "Canonical",
            rearranged_colors,
            include_round_info=False,
        )

    def _update_first_state(
        self,
        f_cgs_eq_t_cgs, # Whether the True and False cache game states are equal.
        other_lb_component,
        p_this_gs,
        vpt_NO_m,
        qs_dict,
        wgs,
        cache_gs,
        curr_cache_result,
        minimal_vs_list,
        working_cwa_set_convert_cache,
        depth,
        round_depth,
    ):
        """
        Returns
        ------
        (cache_result, calc_pruned)
        """
        if f_cgs_eq_t_cgs:
            vpt_this_state = vpt_NO_m
        else:
            vpt_this_state = solver_utils.divide_2tup_by_p(
                solver_utils.subtract_2tup(vpt_NO_m, other_lb_component),
                p_this_gs
            )
        # We know that this state's lb < vpt_this_state, b/c otherwise would have pruned this when
        # seeing if the first node exceeds its threshold.
        return self._update_gs_evaluation(
            qs_dict                       = qs_dict,
            wgs                           = wgs,
            cache_gs                      = cache_gs,
            curr_cache_result             = curr_cache_result,
            vpt                           = vpt_this_state,
            check_one_answer              = (curr_cache_result[-1] is self.double_zero),
            minimal_vs_list               = minimal_vs_list,
            working_cwa_set_convert_cache = working_cwa_set_convert_cache,
            depth                         = depth,
            round_depth                   = round_depth,
        )

    def _update_second_state(
        self,
        other_lb_component,
        p_this_gs,
        vpt_NO_m,
        qs_dict,
        wgs,
        cache_gs,
        curr_cache_result,
        minimal_vs_list,
        working_cwa_set_convert_cache,
        depth,
        round_depth,
    ):
        """
        Returns
        ------
        (cache_result, calc_pruned)
        """
        vpt_this_state = solver_utils.divide_2tup_by_p(
            solver_utils.subtract_2tup(vpt_NO_m, other_lb_component),
            p_this_gs
        )
        # We know that this state's lb < vpt_this_state, b/c otherwise would have pruned this earlier
        return self._update_gs_evaluation(
            qs_dict                       = qs_dict,
            wgs                           = wgs,
            cache_gs                      = cache_gs,
            curr_cache_result             = curr_cache_result,
            vpt                           = vpt_this_state,
            check_one_answer              = (curr_cache_result[-1] is self.double_zero),
            minimal_vs_list               = minimal_vs_list,
            working_cwa_set_convert_cache = working_cwa_set_convert_cache,
            depth                         = depth,
            round_depth                   = round_depth,
        )

    def _update_gs_evaluation(
        self,
        qs_dict,
        wgs,
        cache_gs,
        curr_cache_result,
        vpt,
        check_one_answer, # False for new_cache_gs
        minimal_vs_list,  # None for new_cache_gs
        working_cwa_set_convert_cache, # None for new_cache_gs
        depth,
        round_depth,
    ):
        """
        Returns
        ------
        (cache_result, calc_pruned)
        """
        curr_cache_result_evdepth = curr_cache_result[0]
        curr_cache_result_pruned = curr_cache_result[1]
        while True:
            rd_to_evaluate_to = curr_cache_result_evdepth + (not curr_cache_result_pruned)
            (curr_cache_result, curr_calc_pruned) = self._calculate_best_move(
                qs_dict                       = qs_dict,
                game_state                    = wgs,
                cache_game_state              = cache_gs,
                pre_existing_cache_result     = curr_cache_result,
                vpt                           = vpt,
                check_one_answer              = check_one_answer,
                minimal_vs_list               = minimal_vs_list,
                working_cwa_set_convert_cache = working_cwa_set_convert_cache,
                depth                         = depth + 1,
                round_depth                   = rd_to_evaluate_to,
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

    def _calculate_best_move(
        # WARN: changing these arguments will require changing the function _const_args_to_calc in this class, as well as the portion of iterative_deepen that updates the new args.
        self,
        qs_dict,
        game_state: Game_State,
        cache_game_state: Game_State,
        pre_existing_cache_result,
        vpt,
        check_one_answer: bool,
        minimal_vs_list: list[int],
        working_cwa_set_convert_cache,
        depth,
        round_depth,
    ):
        # self.calculate_call_id += 1
        # call_id = self.calculate_call_id # save call_id for this call so future calls don't overwrite it

        is_begin_round_state = game_state.proposal_used_this_round is None
        search_best_rq = pre_existing_cache_result[2]
        if solver_utils.roughly_lt_2tup(search_best_rq, vpt):
            vpt = search_best_rq

        if check_one_answer:
            if self.one_answer_left(game_state):
                # caching end game states uses up too much memory. And constantly checking
                # this setting wastes time unnecessarily
                # if config.CACHE_END_STATES:
                #     self._evaluations_cache[cache_game_state] = self.end_game_eval
                return self.end_game_calc_result
            # There is not one answer left, but we now know a lower bound is (is_begin_round_state, 1),
            # whereas the previous best known lower bound was (0, 0), since there could have been
            # 1 answer left. So now we have an opportunity to prune.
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
        ), f"\n{pre_existing_cache_result = }\n{round_depth = }\n{vpt = }\n{game_state = }\n{cache_game_state = }"
        # ), f"\n{call_id = :,}\n{pre_existing_cache_result = }\n{round_depth = }\n{vpt = }\n{game_state = }\n{cache_game_state = }"

        if is_begin_round_state:
            if (round_depth == 0):
                assert solver_utils.roughly_gt_2tup(vpt, self.double_one)
                self._evaluations_cache[cache_game_state] = self.round_depth_cutoff_cache
                return self.round_depth_cutoff_calc
            working_cwa_set_convert_cache = dict()
            minimal_vs_list = self.calc_min_vs_list(self, game_state)
            qs_dict = solver_utils.full_filter(qs_dict, game_state.cwa_set)
            round_depth -= 1

        ######################################## DEBUGGING ###################################################
        # self._print_canonical_form_info(game_state, cache_game_state, max_num_forms=500)
        ######################################## DEBUGGING ###################################################

        search_best_rq_NO_m = solver_utils.subtract_move_cost_from_rq(search_best_rq, is_begin_round_state)
        search_curr_evdepth_LB_rq_NO_m = self.start_search_cost
        mplb_NO_m = search_best_rq_NO_m
        beat_vertical_prune_threshold = False
        vpt_NO_m = solver_utils.subtract_move_cost_from_rq(vpt, is_begin_round_state)
        min_round_depth = inf
        evdepth_infinity = False
        best_move = None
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
            minimal_vs_list,
            working_cwa_set_convert_cache,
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


            # LABEL: Prune Before Block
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
                    f_and_t_cache_states_equal = (f_state_Cgs.cwa_set == t_state_Cgs.cwa_set)
                    (f_result_cache, calc_pruned) = self._update_first_state(
                        f_cgs_eq_t_cgs                = f_and_t_cache_states_equal,
                        other_lb_component            = lb_component_T,
                        p_this_gs                     = p_false,
                        vpt_NO_m                      = vpt_NO_m,
                        qs_dict                       = qs_dict,
                        wgs                           = f_state_Wgs,
                        cache_gs                      = f_state_Cgs,
                        curr_cache_result             = f_result_cache,
                        minimal_vs_list               = minimal_vs_list,
                        working_cwa_set_convert_cache = working_cwa_set_convert_cache,
                        depth                         = depth,
                        round_depth                   = round_depth,
                    )
                    # LABEL: Prune False
                    f_lower_bound = f_result_cache[-1]
                    lb_component_F = solver_utils.mul_2tup_by_p(f_lower_bound, p_false)
                    if f_and_t_cache_states_equal:
                        t_result_cache = f_result_cache
                        lb_component_T = lb_component_F
                    else:
                        fresh_t_result_cache = self._evaluations_cache.get(
                            t_state_Cgs,
                            self.never_seen_cache_res
                            )
                        if (fresh_t_result_cache is not t_result_cache):
                            console.print(
                                display.INFO_NOTE_TEXT,
                                "Updating the false state has updated the true state, even though they are unequal. While this is not necessarily an error, it is interesting, and you should investigate further."
                                )
                            assert (
                                self._strictly_better_evaluation(fresh_t_result_cache, t_result_cache)
                                and self._lb_and_ub_eq_or_better(fresh_t_result_cache, t_result_cache)
                                ), "You replaced t_state's evaluation with something that is not strictly better."
                            t_result_cache = fresh_t_result_cache
                            t_lower_bound = t_result_cache[-1]
                            lb_component_T = solver_utils.mul_2tup_by_p(t_lower_bound, p_true)
                            currnode_LB_rq_NO_m = (
                                lb_component_F[0] + lb_component_T[0], lb_component_F[1] + lb_component_T[1]
                                )
                            if calc_pruned or solver_utils.roughly_geq_2tup(currnode_LB_rq_NO_m, vpt_NO_m):
                                if solver_utils.roughly_gt_2tup(mplb_NO_m, currnode_LB_rq_NO_m):
                                    mplb_NO_m = currnode_LB_rq_NO_m
                                if depth < self.num_concurrent_tasks:
                                    self.progress.update(self.depth_to_tasks_l[depth], advance=1)
                                continue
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
                    (t_result_cache, calc_pruned) = self._update_second_state(
                        other_lb_component            = lb_component_F,
                        p_this_gs                     = p_true,
                        vpt_NO_m                      = vpt_NO_m,
                        qs_dict                       = qs_dict,
                        wgs                           = t_state_Wgs,
                        cache_gs                      = t_state_Cgs,
                        curr_cache_result             = t_result_cache,
                        minimal_vs_list               = minimal_vs_list,
                        working_cwa_set_convert_cache = working_cwa_set_convert_cache,
                        depth                         = depth,
                        round_depth                   = round_depth,
                    )
                    # LABEL: Prune True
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
            if (f_evdepth < min_round_depth):
                min_round_depth = f_evdepth
            if (t_evdepth < min_round_depth):
                min_round_depth = t_evdepth

            if (true_needs_update or false_needs_update):
                currnode_LB_rq_NO_m = (
                    lb_component_F[0] + lb_component_T[0], lb_component_F[1] + lb_component_T[1]
                )

            # TODO: if not may need update, once move info has upper bound, don't calculate this
            if (f_evdepth == inf) and (t_evdepth == inf):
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
            (
                (search_curr_evdepth_LB_rq_NO_m is self.start_search_cost)
                or solver_utils.roughly_geq_2tup(search_best_rq_NO_m, search_curr_evdepth_LB_rq_NO_m)
            ),\
            f"\nlower bound NO m: {search_curr_evdepth_LB_rq_NO_m}\nbest so far NO m: {search_best_rq_NO_m}\n{game_state}"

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
                    qs_dict                       = qs_dict,
                    wgs                           = new_gs,
                    cache_gs                      = new_gs_cache_state,
                    curr_cache_result             = new_gs_cache_result,
                    vpt                           = vpt,
                    check_one_answer              = False,
                    minimal_vs_list               = None, # next invocation will recalculate minimal_vs_list.
                    working_cwa_set_convert_cache = None, # next invocation will create a new one
                    depth                         = depth,
                    round_depth                   = round_depth,
                )
            else:
                cache_answer = new_gs_cache_result
                calc_pruned = False
            self._evaluations_cache[cache_game_state] = cache_answer
            return (cache_answer, calc_pruned)

        # have found at least one move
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
            if beat_vertical_prune_threshold:
                vpt = solver_utils.add_move_cost_to_rq(vpt_NO_m, False) # it is not a begin_round_state here.
            raise NotImplementedError("Have not implemented consider end round early for nightmare!")

        # TODO: code to consider ending a round early despite having useful moves.
        self._evaluations_cache[cache_game_state] = cache_answer
        return (cache_answer, not beat_vertical_prune_threshold)


    def _const_args_to_calc(self, working_gs: Game_State) -> dict[str: object]:
        cache_state = self._easy_working_gs_to_cache_gs(working_gs)
        minimal_vs_list = self.calc_min_vs_list(self, working_gs)
        return {
            "qs_dict"          : self.qs_dict,
            "game_state"       : working_gs,
            "cache_game_state" : cache_state,
            "check_one_answer" : False,
            "depth"            : 0,
            # Additional args specific to nightmare solvers.
            "minimal_vs_list"               : minimal_vs_list,
            "working_cwa_set_convert_cache" : dict(),
        }

    def _easy_working_gs_to_cache_gs(self, working_game_state: Game_State):
        """
        A convenience function for converting a `working_game_state` to a cache_game_state (no permutation info needed). This is used by filter_cache.
        """
        return self.convert_working_gs_to_cache_gs(working_game_state, self, dict())

    def exist_moves(self, curr_working_gs):
        """
        Return True if there are any potentially useful moves to be made in this state with the current proposal_used_this_round. If said proposal is none, return True if there are useful moves to be made this round using any proposal.
        """
        # TODO: make a version of this function which does not rely on get_and_apply_moves or on
        #       create_move_info. See doc section "Small Improvements" item "exist_moves".
        minimal_vs_list = self.calc_min_vs_list(self, curr_working_gs)
        (moves_exist, _, _) = self.get_and_apply_moves(
            curr_working_gs,
            self.qs_dict,
            minimal_vs_list,
            dict(),
            self.double_zero,
            self.double_zero,
            -1,
            force_set_intersect=True
        )
        return moves_exist

    def _easy_get_list_move_infos(self, working_gs):
        raise NotImplementedError(
            "Haven't updated this to work with the new get_and_apply_moves function yet."
        )
        minimal_vs_list = self.calc_min_vs_list(self, working_gs)
        (_, _, move_infos) = self.get_and_apply_moves(
            working_gs,
            self.qs_dict,
            minimal_vs_list,
            dict(),
            self.double_inf,
            self.double_inf,
            force_set_intersect=True
        )
        return move_infos