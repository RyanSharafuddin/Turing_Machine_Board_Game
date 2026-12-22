import numpy as np # pyright: ignore[reportUnusedImport]
from rich.style import Style

# see https://www.eggradients.com/shades-of-color or https://rgbcolorpicker.com/random/true
# also see https://rich.readthedocs.io/en/latest/appendix/colors.html#appendix-colors for more colors
COLORS = [
    "#79FB00",
    "#FF9D00",
    "#0800FF",
    "#F1ADF5",
    "#DF228B",
    "#EBCB57",
    "#8245BD",
    "#FF69B4",
    "#A71D44",
    "#6FC4EE",
    "#B20FFD",
    "#1A9050",
    "#FD9E7b",
    "#9C5642",
    "#6A26A2",
    "#00FF7F",
    "#FF7780",
    "#F22410",
    "#EE8727",
    "#AF4109",
    "#F2E32D",
    "#BC0B6F",
    "#2BAE7B",
    "#80AA33",
    "#01796F",
    "#CE5908",
    "#A94064",
    "#FF007F",
    "#FF77FF",
    "#FF66CC",
    "#EDC9AF",
    "#F0DC82",
    "#0095FD",
    "#38B5A9",
    "#BE7437",
    "#72D080",
    "#659653",
    "#00FFFF",
    "#D7AF00"
]

# Displaying
# TREE_BACKGROUND_COLOR      = "#690969"
TREE_BACKGROUND_COLOR      = "#420342" # Both seem reasonable
NEW_ROUND_BACKGROUND_COLOR = "#D102D1"
NEW_ROUND_EARLY_BG_COLOR   = "#FF0048"
SHOW_RC_NUMS_IN_PROBLEM    = True          # Display rule card numbers when displaying a problem?
PROBLEM_TITLE_COLOR        = "#FFAF00" # problem titles when displaying problem; not in the problem table.
PROPOSAL_COLOR             = "#00FFAA" # currently only used in partition tables
HEX_COLOR                  = "#FFD7AF" # color of hex numbers when displaying bitsets.
# verifier colors used for partition table column titles/canonical form bitsets. + look pretti in VSCode c:
VERIFIER_COLORS = ["#FF00EA", "#D84B60", "#14A990", "#3E53DE", "#FFE600", "#FF7B00"]

# Settings for displaying the available problems table and final printing table.
SHOW_COST_OTHER            = True # next to all standard mode problem costs, show the cost for equivalent nightmare mode problem, and vice-versa.
PROBLEM_TABLE_HEADER_COLOR = "#D700D7"
RULE_CARD_NUMS_COLOR       = "#FFAFFF"
PROBLEM_ID_COLOR           = "#00D7FF"
PROBLEM_TABLE_BORDER       = "#FF8700"
SHOW_ALL_RCS               = False # show all rc numbers in problem table? If False, only show num verifiers.
STACK_EXTREME_RULE_CARDS   = True  # stack the rule card numbers on top of each other in extreme mode?
NUM_V_COLORS               = ['#00FF00', "#FFFF00", "#FF0000"]
ROUND_COST_STYLE           = "#E34984"
QUERY_COST_STYLE           = "#7B00FF"
NUM_COMBOS_STYLE           = "d #00ff95" # consider putting a d in front to make it dim.
PERFECT_COST_STYLE         = "#FFD700" # #FFFF5F #FFD700 #FFFF00 #FFFF5F #FFD787
SHOW_BRANCH_NAME           = True        # Whether to show the branch name in problem table title.
STANDARD_EXTREME_NIGHTMARE_MODE_COLORS = ['#00FF00', "#FFFF00", "#FF0000"]

# Used for printing out info related to where pickles are stored and how much time and space solvers used.
FILENAME_COLOR = "#00FF00"
COLOR_OF_TIME  = "#FF00B7"
COLOR_OF_SPACE = "#0099FF" # previously #00FFFF

# whether to print each unique answer in a unique color, or only print it once in the tables
WRITE_ANSWERS_MULTIPLE_TIMES_COLOR = True
SHOW_COMBOS_IN_TREE   = False # Print combos in trees in display_problem_solution()
P_ORDER               = True  # Display tables in permutation order in nightmare mode (no effect other modes)
LINES_BETWEEN_ANSWERS = False # print a line b/t every unique answer in answer tables
DISPLAY               = True  # display the problem when asked to solve
PRINT_COMBOS          = True  # print remaining combos after every query in play()

SMALL_WARN = Style.parse("hot_pink") # #FF5FD7
BIG_WARN   = Style.parse("b red")
INFO_STYLE = Style.parse("#AF87FF")
LINK_COLOR = "blue1" # #0000FF


# Solver workings
A_TOL                    = 1e-8
REL_TOL                  = 0
DISABLE_GC               = True  # disable the garbage collector while solve()ing.
CACHE_END_STATES         = False # whether to cache the end states into the evaluations_cache
CONSIDER_END_ROUND_EARLY = False # See explanations near end of _calculate_best_move() in the Solver and Solver_Nightmare classes.
STANDARD_BITSET_TYPE     = (     # cache game state set type in standard mode. Choose 1.
    set
    # int
    # np.ndarray
)
NIGHTMARE_BITSET_TYPE    = (     # cache game state set type in standard mode. Choose 1.
    int
    # np.ndarray
)
ND_ARR_DTYPE             = (     # the type of int nd_array bitsets store. Choose 1.
    np.uint8
    # np.uint16
    # np.uint32
    # np.uint64
)
STANDARD_HEURISTIC       = 2     # integer from 0 to 3 inclusive.
NIGHTMARE_HEURISTIC      = 2     # integer from 0 to 3 inclusive.
CAPITULATE_HEURISTIC     = 3     # integer from 0 to 3 inclusive.

# Change How Debugging Information Is Displayed
PARTITION_DIVIDER          = '│' # options: '│' and '|'. For printing partition dictionary.
PARTITION_TABLE_ROW_STYLES = ["", "on #1f1f1f"] # options: [""] for all same or ["", "on #1f1f1f"] to zebra
ANSWER_TABLE_ROW_STYLES    = PARTITION_TABLE_ROW_STYLES
CWA_BITSETS_BASE_16        = False # whether to display cwa bit sets in base 16 (if they are to be displayed)
S_MODE_PROGRESS_BARS_DICT  = {     # dictionary of num_verifiers : num_progress_bars in standard mode

}
S_MODE_DEFAULT_PROGRESS_BARS = 1     # default number of progress bars in standard mode
N_MODE_PROGRESS_BARS_DICT    = {     # dictionary of num_verifiers : num_progress_bars in nightmare mode
    4: 4,
    5: 7,
    6: 7,
}
N_MODE_DEFAULT_PROGRESS_BARS = 4     # default number of progress bars in nightmare mode
MIN_MOVES_TO_SHOW            = 7     # do not show progress bars if they have less than this # of moves
COST_PRECISION               = 3     # Number of decimal digits to show in rounded/truncated costs.
MEM_PRECISION                = 2     # Decimal digits for num GB/MB. Num bytes is exact

# Change Whether Debugging Informations Is Displayed
PRINT_POST_SOLVE_DEBUG_INFO = True
PRINT_WIDE_TREES            = False # Whether to print trees that are too wide for the console.
CALCULATE_EVCACHE_MEM_USAGE = True # WARN: Takes a lot of memory/time.
PRINT_SD_COLOR_DICT         = False # Print the Solver_Displayer's answer to color dictionary?
SHOW_LOCALS                 = True # print local variables when an unexpected exception occurs?
LOCALS_MAX_LENGTH           = 5     # max length of local containers to print before truncating.
DISPLAY_CWA_BITSETS         = False # Display all the cwa bitsets at the beginning when displaying problem?
PLAY_ANS_TABLE_MAX_LEN      = 400   # Don't print remaining answer tables longer than this in play()
KNOWN_KILLED_9_PROBLEMS     = {"C5MR03_N", "I64L26L"} # don't auto-test these.

# Directory paths, from perspective of controller.py.
VERSION_NAME               = "VPT_Reorder_BR_H2_1" # The name of this version of the program
PICKLE_DIRECTORY           = f"Outputs/Pickles/{VERSION_NAME}" # Where all pickled solvers go.
TREE_DIRECTORY             = f"Outputs/Trees/{VERSION_NAME}"   # Tree display output.
USER_PROBS_FILE_NAME       = "src/problems/user_problems.txt"
PROB_INFO_PICKLE_FILE_NAME = f"{PICKLE_DIRECTORY}/prob_info_pickle_file.bin"
PROBLEM_INFO_TXT_FILE_NAME = "src/problems/Version_Controlled_Metadata/problem_comments.txt"
TEMP_PROBLEM_FILE          = "Outputs/Temp_Problem_File.txt"
PROB_INFO_SEPARATOR        = '│'