import cv2
import numpy as np
import struct
import mido

from collections import Counter
from functools import lru_cache

from vfd_builtin_font import BUILTINS


# ============================================================
# SECTION 1
#
# FILE CONFIGURATION
# ============================================================

INPUT_VIDEO = (
    "C:/Users/tylim/Downloads/output_100x28.mp4"
)

MIDI_FILE = (
    "C:/Users/tylim/Downloads/bad_apple.mid"
)

OUTPUT_FILE = (
    "badapple_vfd_audio.bin"
)


# ============================================================
# SECTION 2
#
# VIDEO / DISPLAY CONFIGURATION
# ============================================================

WIDTH = 100
HEIGHT = 28

CHAR_WIDTH = 5
CHAR_HEIGHT = 7

CHAR_COLS = 20
CHAR_ROWS = 4

CHAR_COUNT = (
    CHAR_COLS
    * CHAR_ROWS
)


# ------------------------------------------------------------
# Output FPS
# ------------------------------------------------------------
#
# None:
#     preserve the source video FPS
#
# Example:
#
#     TARGET_FPS = 18.0
#
# would generate an actual 18 FPS VFP3 file instead.
#
# Leave None if you are trying to push the renderer toward
# the video's native FPS.
# ------------------------------------------------------------

TARGET_FPS = None


# ============================================================
# SECTION 3
#
# IMAGE PROCESSING
# ============================================================

THRESHOLD = 128


# ------------------------------------------------------------
# Threshold mode
# ------------------------------------------------------------
#
# "fixed"
#     use THRESHOLD
#
# "otsu"
#     automatically choose threshold for each frame
# ------------------------------------------------------------

THRESHOLD_MODE = "fixed"


# ============================================================
# SECTION 4
#
# CUSTOM CHARACTER CONFIGURATION
# ============================================================

CUSTOM_BASE = 0x80

CUSTOM_COUNT = 16

CUSTOM_BYTES_PER_GLYPH = 5

CUSTOM_DATA_BYTES = (
    CUSTOM_COUNT
    * CUSTOM_BYTES_PER_GLYPH
)


# ============================================================
# SECTION 5
#
# SCREEN DATA
# ============================================================

SCREEN_DATA_BYTES = (
    CHAR_COUNT
)


# ============================================================
# SECTION 6
#
# MIDI / BUZZER CONFIGURATION
# ============================================================

MELODY_TRACKS = [
    6,  # Vocals
    5,  # Synth1
    4,  # Synth2
    7,  # Guitar
]


# ------------------------------------------------------------
# MIDI synchronization
#
# Negative:
#     MIDI starts earlier
#
# Positive:
#     MIDI starts later
# ------------------------------------------------------------

MIDI_OFFSET_SECONDS = 0.0


# ------------------------------------------------------------
# Useful passive-buzzer frequency range
# ------------------------------------------------------------

MIN_BUZZER_FREQ = 200

MAX_BUZZER_FREQ = 2000


AUDIO_DATA_BYTES = 2


# ============================================================
# SECTION 7
#
# VFP3 FRAME FORMAT
# ============================================================
#
# Bytes 0-79:
#
#     16 custom glyphs
#     16 × 5 bytes
#
# Bytes 80-159:
#
#     80 screen character codes
#
# Bytes 160-161:
#
#     uint16 buzzer frequency
#
# Total:
#
#     162 bytes/frame
# ============================================================

FRAME_BYTES = (
    CUSTOM_DATA_BYTES
    + SCREEN_DATA_BYTES
    + AUDIO_DATA_BYTES
)


# ============================================================
# SECTION 8
#
# ROM FONT PREPARATION
# ============================================================

BUILTIN_ITEMS = list(
    BUILTINS.items()
)


print(
    f"Loaded {len(BUILTIN_ITEMS)} "
    f"built-in VFD glyphs."
)


# ============================================================
# SECTION 9
#
# GLYPH DISTANCE
# ============================================================

def glyph_distance(
    a,
    b
):
    """
    Hamming distance between two 35-pixel glyphs.

    Lower = better match.
    """

    return (
        a ^ b
    ).bit_count()


# ============================================================
# SECTION 10
#
# FIND BEST BUILT-IN ROM GLYPH
# ============================================================

@lru_cache(
    maxsize=65536
)
def best_builtin(
    cell
):
    """
    Find closest ROM glyph to a 35-bit source-cell mask.

    Returns:

        character_code,
        distance
    """

    best_code = None

    best_distance = 36


    for (
        code,
        pattern
    ) in BUILTIN_ITEMS:

        distance = (
            glyph_distance(
                cell,
                pattern
            )
        )


        if (
            distance
            < best_distance
        ):

            best_code = (
                code
            )

            best_distance = (
                distance
            )


            if distance == 0:
                break


    return (
        best_code,
        best_distance
    )


# ============================================================
# SECTION 11
#
# CONVERT A 5x7 CELL INTO A 35-BIT MASK
# ============================================================

def cell_to_mask(
    bitmap,
    char_x,
    char_y
):
    """
    Convert one display cell into a 35-bit integer.

    Pixel ordering matches the VFD custom-character command:

        P1  = bit 0
        P2  = bit 1
        ...
        P35 = bit 34

    Pixels are read row-major.
    """

    start_x = (
        char_x
        * CHAR_WIDTH
    )

    start_y = (
        char_y
        * CHAR_HEIGHT
    )


    mask = 0

    bit_index = 0


    for y in range(
        CHAR_HEIGHT
    ):

        for x in range(
            CHAR_WIDTH
        ):

            if bitmap[
                start_y + y,
                start_x + x
            ]:

                mask |= (
                    1 << bit_index
                )


            bit_index += 1


    return mask


# ============================================================
# SECTION 12
#
# SPLIT FRAME INTO 80 CELLS
# ============================================================

def extract_cells(
    bitmap
):
    """
    Split the 100x28 framebuffer into:

        20 columns
        ×
        4 rows

    producing 80 individual 5x7 masks.
    """

    cells = []


    for char_y in range(
        CHAR_ROWS
    ):

        for char_x in range(
            CHAR_COLS
        ):

            cells.append(
                cell_to_mask(
                    bitmap,
                    char_x,
                    char_y
                )
            )


    return cells


# ============================================================
# SECTION 13
#
# SELECT ALL 16 CUSTOM GLYPHS
# ============================================================

def select_custom_glyphs(
    cells
):
    """
    Select 16 useful custom characters.

    Algorithm:

    1. Determine error using ROM glyphs only.
    2. Consider every unique 5x7 pattern in the frame.
    3. Determine how much each candidate would reduce total
       display error.
    4. Select the best candidate.
    5. Recalculate remaining error.
    6. Continue until all 16 slots are occupied.

    Unlike the earlier version, the algorithm DOES NOT stop
    merely because the next glyph produces zero improvement.

    Therefore all 16 custom slots are filled whenever the
    frame contains at least 16 unique source patterns.
    """

    # --------------------------------------------------------
    # Determine initial ROM-only error
    # --------------------------------------------------------

    current_distances = []


    for cell in cells:

        (
            _,
            distance
        ) = best_builtin(
            cell
        )

        current_distances.append(
            distance
        )


    # --------------------------------------------------------
    # Count source-pattern usage
    # --------------------------------------------------------

    frequency = Counter(
        cells
    )


    # --------------------------------------------------------
    # Unique source patterns
    #
    # Most frequently occurring patterns are placed first so
    # frequency can be used as a deterministic tie breaker.
    # --------------------------------------------------------

    candidates = sorted(
        frequency.keys(),
        key=lambda mask: (
            frequency[mask]
        ),
        reverse=True
    )


    selected = []


    # --------------------------------------------------------
    # Fill all 16 available custom-character slots
    # --------------------------------------------------------

    while (
        len(selected)
        < CUSTOM_COUNT
        and
        len(selected)
        < len(candidates)
    ):

        best_candidate = None

        # -1 intentionally allows a zero-improvement glyph.
        best_improvement = -1

        best_usage = -1


        # ----------------------------------------------------
        # Test every unused candidate
        # ----------------------------------------------------

        for candidate in candidates:

            if candidate in selected:
                continue


            improvement = 0


            for (
                cell,
                old_distance
            ) in zip(
                cells,
                current_distances
            ):

                new_distance = (
                    glyph_distance(
                        cell,
                        candidate
                    )
                )


                if (
                    new_distance
                    < old_distance
                ):

                    improvement += (
                        old_distance
                        - new_distance
                    )


            usage = (
                frequency[
                    candidate
                ]
            )


            # ------------------------------------------------
            # Better total visual improvement
            # ------------------------------------------------

            if (
                improvement
                > best_improvement
            ):

                best_candidate = (
                    candidate
                )

                best_improvement = (
                    improvement
                )

                best_usage = (
                    usage
                )


            # ------------------------------------------------
            # Tie:
            #
            # choose the pattern used by more screen cells
            # ------------------------------------------------

            elif (
                improvement
                == best_improvement
                and
                usage > best_usage
            ):

                best_candidate = (
                    candidate
                )

                best_usage = (
                    usage
                )


        if best_candidate is None:
            break


        selected.append(
            best_candidate
        )


        # ----------------------------------------------------
        # Update current best error
        # ----------------------------------------------------

        for index, cell in enumerate(
            cells
        ):

            distance = (
                glyph_distance(
                    cell,
                    best_candidate
                )
            )


            if (
                distance
                < current_distances[
                    index
                ]
            ):

                current_distances[
                    index
                ] = (
                    distance
                )


    # --------------------------------------------------------
    # VFP3 always contains exactly 16 definitions.
    #
    # A frame can theoretically contain fewer than 16 unique
    # 5x7 source patterns.
    # --------------------------------------------------------

    if selected:

        filler = (
            selected[0]
        )

    else:

        filler = 0


    while (
        len(selected)
        < CUSTOM_COUNT
    ):

        selected.append(
            filler
        )


    return selected


# ============================================================
# SECTION 14
#
# TEMPORAL CUSTOM-GLYPH SLOT STABILITY
# ============================================================

def preserve_custom_slots(
    selected,
    previous
):
    """
    Keep custom glyphs in the same character-code slots across
    adjacent frames whenever possible.

    Example:

        Previous:

            0x80 = A
            0x81 = B
            0x82 = C

        New selected patterns:

            C
            A
            D

        Rearrange to:

            0x80 = A
            0x81 = D
            0x82 = C

    This reduces:

        custom RAM rewrites

    and often also reduces:

        screen-code changes

    without changing the available set of glyphs.
    """

    if previous is None:

        return list(
            selected
        )


    result = [
        None
    ] * CUSTOM_COUNT


    remaining = list(
        selected
    )


    # --------------------------------------------------------
    # Preserve exact old slot matches
    # --------------------------------------------------------

    for slot in range(
        CUSTOM_COUNT
    ):

        old_pattern = (
            previous[
                slot
            ]
        )


        if (
            old_pattern
            in remaining
        ):

            result[
                slot
            ] = (
                old_pattern
            )

            remaining.remove(
                old_pattern
            )


    # --------------------------------------------------------
    # Put remaining new patterns into remaining slots
    # --------------------------------------------------------

    remaining_index = 0


    for slot in range(
        CUSTOM_COUNT
    ):

        if (
            result[
                slot
            ]
            is not None
        ):

            continue


        result[
            slot
        ] = (
            remaining[
                remaining_index
            ]
        )

        remaining_index += 1


    return result


# ============================================================
# SECTION 15
#
# ASSIGN CHARACTER CODE TO EACH SCREEN CELL
# ============================================================

def assign_screen_codes(
    cells,
    custom_glyphs
):
    """
    Compare every source cell against:

        all usable ROM characters

    and:

        all 16 current custom glyphs

    Then select the candidate with minimum Hamming distance.
    """

    screen_codes = []


    for cell in cells:

        (
            best_code,
            best_distance
        ) = best_builtin(
            cell
        )


        # ----------------------------------------------------
        # Test all 16 custom characters
        # ----------------------------------------------------

        for (
            custom_index,
            custom_pattern
        ) in enumerate(
            custom_glyphs
        ):

            distance = (
                glyph_distance(
                    cell,
                    custom_pattern
                )
            )


            if (
                distance
                < best_distance
            ):

                best_distance = (
                    distance
                )

                best_code = (
                    CUSTOM_BASE
                    + custom_index
                )


                if distance == 0:
                    break


        screen_codes.append(
            best_code
        )


    return screen_codes


# ============================================================
# SECTION 16
#
# PACK CUSTOM GLYPH FOR VFD
# ============================================================

def pack_custom_glyph(
    mask
):
    """
    Convert one 35-bit custom-character mask into the five
    bytes expected by the Noritake VFD.
    """

    pattern_bytes = []


    for byte_index in range(5):

        value = 0


        for bit_index in range(8):

            pixel_index = (
                byte_index * 8
                + bit_index
            )


            if pixel_index >= 35:
                break


            if mask & (
                1 << pixel_index
            ):

                value |= (
                    1 << bit_index
                )


        pattern_bytes.append(
            value
        )


    return bytes(
        pattern_bytes
    )


# ============================================================
# SECTION 17
#
# THRESHOLD VIDEO FRAME
# ============================================================

def threshold_frame(
    gray
):
    """
    Convert grayscale framebuffer into 1-bit pixels.
    """

    if (
        THRESHOLD_MODE
        == "otsu"
    ):

        (
            _,
            binary
        ) = cv2.threshold(
            gray,
            0,
            255,
            cv2.THRESH_BINARY
            + cv2.THRESH_OTSU
        )


        return (
            binary != 0
        )


    elif (
        THRESHOLD_MODE
        == "fixed"
    ):

        return (
            gray
            >= THRESHOLD
        )


    else:

        raise ValueError(
            f"Unknown THRESHOLD_MODE: "
            f"{THRESHOLD_MODE}"
        )


# ============================================================
# SECTION 18
#
# PROCESS ONE VIDEO FRAME
# ============================================================

def process_video_frame(
    frame,
    previous_custom_glyphs
):
    """
    Convert one OpenCV video frame into:

        16 custom glyph definitions

        80 screen character codes
    """

    # --------------------------------------------------------
    # Force exact VFD pixel resolution
    # --------------------------------------------------------

    frame = cv2.resize(
        frame,
        (
            WIDTH,
            HEIGHT
        ),
        interpolation=cv2.INTER_AREA
    )


    # --------------------------------------------------------
    # Grayscale
    # --------------------------------------------------------

    gray = cv2.cvtColor(
        frame,
        cv2.COLOR_BGR2GRAY
    )


    # --------------------------------------------------------
    # Binary framebuffer
    # --------------------------------------------------------

    bitmap = threshold_frame(
        gray
    )


    # --------------------------------------------------------
    # Extract 80 cell masks
    # --------------------------------------------------------

    cells = extract_cells(
        bitmap
    )


    # --------------------------------------------------------
    # Select all 16 custom patterns
    # --------------------------------------------------------

    selected_custom = (
        select_custom_glyphs(
            cells
        )
    )


    # --------------------------------------------------------
    # Preserve custom RAM slot assignments between frames
    # --------------------------------------------------------

    custom_glyphs = (
        preserve_custom_slots(
            selected_custom,
            previous_custom_glyphs
        )
    )


    # --------------------------------------------------------
    # Choose character code for all 80 cells
    # --------------------------------------------------------

    screen_codes = (
        assign_screen_codes(
            cells,
            custom_glyphs
        )
    )


    return (
        custom_glyphs,
        screen_codes
    )


# ============================================================
# SECTION 19
#
# DISPLAY-ERROR STATISTICS
# ============================================================

def calculate_frame_error(
    cells,
    custom_glyphs
):
    """
    Calculate total minimum Hamming error for diagnostics.
    """

    total_error = 0


    for cell in cells:

        (
            _,
            best_distance
        ) = best_builtin(
            cell
        )


        for pattern in custom_glyphs:

            distance = (
                glyph_distance(
                    cell,
                    pattern
                )
            )


            if (
                distance
                < best_distance
            ):

                best_distance = (
                    distance
                )


        total_error += (
            best_distance
        )


    return total_error


# ============================================================
# SECTION 20
#
# MIDI TRACK LIST
# ============================================================

def print_midi_tracks(
    midi_file
):
    """
    Display all MIDI tracks.
    """

    midi = mido.MidiFile(
        midi_file
    )


    print()
    print(
        "MIDI tracks:"
    )
    print()


    for (
        index,
        track
    ) in enumerate(
        midi.tracks
    ):

        name = (
            track.name.strip()
        )


        if not name:

            name = (
                "(unnamed)"
            )


        print(
            f"    {index}: "
            f"{name}"
        )


    print()


# ============================================================
# SECTION 21
#
# BUILD MIDI TEMPO MAP
# ============================================================

def build_tempo_map(
    midi
):
    """
    Collect tempo changes as absolute MIDI ticks.
    """

    tempo_events = []


    for track in midi.tracks:

        absolute_tick = 0


        for message in track:

            absolute_tick += (
                message.time
            )


            if (
                message.type
                == "set_tempo"
            ):

                tempo_events.append(
                    (
                        absolute_tick,
                        message.tempo
                    )
                )


    tempo_events.sort(
        key=lambda event: (
            event[0]
        )
    )


    # --------------------------------------------------------
    # Standard MIDI default:
    #
    # 500000 us/beat = 120 BPM
    # --------------------------------------------------------

    if (
        not tempo_events
        or
        tempo_events[0][0] != 0
    ):

        tempo_events.insert(
            0,
            (
                0,
                500000
            )
        )


    return tempo_events


# ============================================================
# SECTION 22
#
# MIDI TICKS -> SECONDS
# ============================================================

def tick_to_seconds(
    target_tick,
    ticks_per_beat,
    tempo_events
):
    """
    Convert absolute MIDI tick position to real time.
    """

    seconds = 0.0

    previous_tick = 0

    current_tempo = (
        500000
    )


    for (
        tempo_tick,
        new_tempo
    ) in tempo_events:

        if (
            tempo_tick
            > target_tick
        ):

            break


        delta_ticks = (
            tempo_tick
            - previous_tick
        )


        seconds += (
            mido.tick2second(
                delta_ticks,
                ticks_per_beat,
                current_tempo
            )
        )


        previous_tick = (
            tempo_tick
        )

        current_tempo = (
            new_tempo
        )


    delta_ticks = (
        target_tick
        - previous_tick
    )


    seconds += (
        mido.tick2second(
            delta_ticks,
            ticks_per_beat,
            current_tempo
        )
    )


    return seconds


# ============================================================
# SECTION 23
#
# MIDI NOTE -> BUZZER FREQUENCY
# ============================================================

def midi_note_to_frequency(
    note
):
    """
    Convert MIDI note to passive-buzzer frequency.

    Notes outside the desired range are moved by octaves.
    """

    frequency = (
        440.0
        * (
            2.0
            ** (
                (note - 69)
                / 12.0
            )
        )
    )


    while (
        frequency
        < MIN_BUZZER_FREQ
    ):

        frequency *= (
            2.0
        )


    while (
        frequency
        > MAX_BUZZER_FREQ
    ):

        frequency /= (
            2.0
        )


    return int(
        round(
            frequency
        )
    )


# ============================================================
# SECTION 24
#
# COMBINE PRIORITY MIDI TRACKS
# ============================================================

def load_priority_melody_events(
    midi_file,
    track_indices
):
    """
    Combine selected MIDI tracks.

    Priority follows list order:

        Vocals
            ↓
        Synth1
            ↓
        Synth2
            ↓
        Guitar

    Highest-priority active track wins.
    """

    midi = mido.MidiFile(
        midi_file
    )


    tempo_events = (
        build_tempo_map(
            midi
        )
    )


    all_events = []


    print()
    print(
        "Buzzer melody priorities:"
    )
    print()


    # --------------------------------------------------------
    # Extract note events
    # --------------------------------------------------------

    for (
        priority,
        track_index
    ) in enumerate(
        track_indices
    ):

        if not (
            0
            <= track_index
            < len(midi.tracks)
        ):

            raise ValueError(
                f"MIDI track "
                f"{track_index} "
                f"does not exist."
            )


        track = (
            midi.tracks[
                track_index
            ]
        )


        print(
            f"    Priority "
            f"{priority + 1}: "
            f"track {track_index} - "
            f"{track.name}"
        )


        absolute_tick = 0


        for message in track:

            absolute_tick += (
                message.time
            )


            # ------------------------------------------------
            # NOTE ON
            # ------------------------------------------------

            if (
                message.type
                == "note_on"
                and
                message.velocity > 0
            ):

                event_time = (
                    tick_to_seconds(
                        absolute_tick,
                        midi.ticks_per_beat,
                        tempo_events
                    )
                )


                event_time += (
                    MIDI_OFFSET_SECONDS
                )


                all_events.append(
                    (
                        event_time,
                        priority,
                        track_index,
                        "on",
                        message.note
                    )
                )


            # ------------------------------------------------
            # NOTE OFF
            # ------------------------------------------------

            elif (
                message.type
                == "note_off"
                or
                (
                    message.type
                    == "note_on"
                    and
                    message.velocity == 0
                )
            ):

                event_time = (
                    tick_to_seconds(
                        absolute_tick,
                        midi.ticks_per_beat,
                        tempo_events
                    )
                )


                event_time += (
                    MIDI_OFFSET_SECONDS
                )


                all_events.append(
                    (
                        event_time,
                        priority,
                        track_index,
                        "off",
                        message.note
                    )
                )


    print()


    # --------------------------------------------------------
    # Sort all tracks onto one timeline
    # --------------------------------------------------------

    all_events.sort(
        key=lambda event: (
            event[0],
            event[1]
        )
    )


    # --------------------------------------------------------
    # Track currently-active notes separately
    # --------------------------------------------------------

    active_notes = {
        track_index: []
        for track_index in track_indices
    }


    output_events = []

    current_frequency = 0


    # --------------------------------------------------------
    # Walk unified timeline
    # --------------------------------------------------------

    for (
        event_time,
        priority,
        track_index,
        event_type,
        note
    ) in all_events:


        if (
            event_type
            == "on"
        ):

            # Remove duplicate note if already present.

            active_notes[
                track_index
            ] = [
                active_note
                for active_note
                in active_notes[
                    track_index
                ]
                if active_note
                != note
            ]


            # Most recently started note goes last.

            active_notes[
                track_index
            ].append(
                note
            )


        else:

            active_notes[
                track_index
            ] = [
                active_note
                for active_note
                in active_notes[
                    track_index
                ]
                if active_note
                != note
            ]


        # ----------------------------------------------------
        # Choose highest priority active track
        # ----------------------------------------------------

        selected_note = None


        for candidate_track in (
            track_indices
        ):

            notes = (
                active_notes[
                    candidate_track
                ]
            )


            if notes:

                selected_note = (
                    notes[-1]
                )

                break


        # ----------------------------------------------------
        # Convert selected note
        # ----------------------------------------------------

        if (
            selected_note
            is None
        ):

            new_frequency = 0

        else:

            new_frequency = (
                midi_note_to_frequency(
                    selected_note
                )
            )


        # ----------------------------------------------------
        # Store only frequency changes
        # ----------------------------------------------------

        if (
            new_frequency
            != current_frequency
        ):

            output_events.append(
                (
                    event_time,
                    new_frequency
                )
            )


            current_frequency = (
                new_frequency
            )


    print(
        f"Combined melody events: "
        f"{len(output_events)}"
    )


    return output_events


# ============================================================
# SECTION 25
#
# MIDI EVENTS -> VIDEO FRAME FREQUENCIES
# ============================================================

def make_frame_frequencies(
    melody_events,
    frame_count,
    fps
):
    """
    Generate exactly one uint16 buzzer frequency per output
    video frame.
    """

    frequencies = np.zeros(
        frame_count,
        dtype=np.uint16
    )


    event_index = 0

    current_frequency = 0


    for frame_number in range(
        frame_count
    ):

        # Use center of frame period.

        frame_time = (
            (frame_number + 0.5)
            / fps
        )


        while (
            event_index
            < len(melody_events)
            and
            melody_events[
                event_index
            ][0]
            <= frame_time
        ):

            current_frequency = (
                melody_events[
                    event_index
                ][1]
            )

            event_index += 1


        frequencies[
            frame_number
        ] = (
            current_frequency
        )


    return frequencies


# ============================================================
# SECTION 26
#
# OPEN VIDEO
# ============================================================

cap = cv2.VideoCapture(
    INPUT_VIDEO
)


if not cap.isOpened():

    raise RuntimeError(
        f"Could not open video: "
        f"{INPUT_VIDEO}"
    )


source_fps = (
    cap.get(
        cv2.CAP_PROP_FPS
    )
)


if (
    source_fps <= 0
    or
    source_fps > 1000
):

    source_fps = 30.0


source_frame_count = int(
    cap.get(
        cv2.CAP_PROP_FRAME_COUNT
    )
)


if (
    source_frame_count <= 0
    or
    source_frame_count
    > 10_000_000
):

    raise RuntimeError(
        "OpenCV could not determine "
        "a valid source frame count."
    )


# ============================================================
# SECTION 27
#
# DETERMINE OUTPUT FRAME RATE
# ============================================================

if TARGET_FPS is None:

    output_fps = (
        source_fps
    )

else:

    output_fps = float(
        TARGET_FPS
    )


if output_fps <= 0:

    raise ValueError(
        "TARGET_FPS must be greater than zero."
    )


source_duration = (
    source_frame_count
    / source_fps
)


output_frame_count = int(
    round(
        source_duration
        * output_fps
    )
)


print()
print(
    f"Source FPS:       "
    f"{source_fps:.3f}"
)

print(
    f"Source frames:    "
    f"{source_frame_count}"
)

print(
    f"Source duration:  "
    f"{source_duration:.3f} seconds"
)

print(
    f"Output FPS:       "
    f"{output_fps:.3f}"
)

print(
    f"Output frames:    "
    f"{output_frame_count}"
)


# ============================================================
# SECTION 28
#
# LOAD MIDI
# ============================================================

print_midi_tracks(
    MIDI_FILE
)


melody_events = (
    load_priority_melody_events(
        MIDI_FILE,
        MELODY_TRACKS
    )
)


frame_frequencies = (
    make_frame_frequencies(
        melody_events,
        output_frame_count,
        output_fps
    )
)


# ============================================================
# SECTION 29
#
# MIDI STATISTICS
# ============================================================

nonzero_frequencies = (
    frame_frequencies[
        frame_frequencies > 0
    ]
)


if (
    len(nonzero_frequencies)
    > 0
):

    audible_frames = int(
        np.count_nonzero(
            frame_frequencies
        )
    )


    audible_percent = (
        audible_frames
        / output_frame_count
        * 100.0
    )


    print(
        f"Buzzer range:     "
        f"{nonzero_frequencies.min()}-"
        f"{nonzero_frequencies.max()} Hz"
    )


    print(
        f"Audio frames:     "
        f"{audible_frames}/"
        f"{output_frame_count} "
        f"({audible_percent:.1f}%)"
    )


else:

    print(
        "WARNING: MIDI produced "
        "no nonzero frequencies."
    )


# ============================================================
# SECTION 30
#
# CREATE VFP3 FILE
# ============================================================

actual_frames = 0

previous_custom_glyphs = None

previous_screen_codes = None


# Diagnostics

total_custom_changes = 0

total_screen_changes = 0


with open(
    OUTPUT_FILE,
    "wb"
) as output:


    # ========================================================
    # Write VFP3 header
    # ========================================================

    output.write(
        b"VFP3"
    )


    output.write(
        struct.pack(
            "<H",
            WIDTH
        )
    )


    output.write(
        struct.pack(
            "<H",
            HEIGHT
        )
    )


    # Placeholder frame count.
    #
    # Updated when processing finishes.

    output.write(
        struct.pack(
            "<I",
            0
        )
    )


    output.write(
        struct.pack(
            "<f",
            output_fps
        )
    )


    # ========================================================
    # Process each output frame
    # ========================================================

    for output_frame_number in range(
        output_frame_count
    ):


        # ----------------------------------------------------
        # Determine desired source-video timestamp
        # ----------------------------------------------------

        output_time = (
            output_frame_number
            / output_fps
        )


        source_frame_index = int(
            round(
                output_time
                * source_fps
            )
        )


        if (
            source_frame_index
            >= source_frame_count
        ):

            source_frame_index = (
                source_frame_count
                - 1
            )


        # ----------------------------------------------------
        # Seek only when output FPS differs from source FPS.
        #
        # When FPS matches, sequential reading is faster.
        # ----------------------------------------------------

        if (
            abs(
                output_fps
                - source_fps
            )
            < 0.0001
        ):

            ok, frame = (
                cap.read()
            )


        else:

            cap.set(
                cv2.CAP_PROP_POS_FRAMES,
                source_frame_index
            )


            ok, frame = (
                cap.read()
            )


        if not ok:

            print(
                "\nCould not read source frame."
            )

            break


        # ====================================================
        # Convert frame to VFD representation
        # ====================================================

        (
            custom_glyphs,
            screen_codes
        ) = process_video_frame(
            frame,
            previous_custom_glyphs
        )


        # ====================================================
        # Diagnostic:
        #
        # Count custom-glyph changes
        # ====================================================

        if (
            previous_custom_glyphs
            is None
        ):

            custom_changes = (
                CUSTOM_COUNT
            )


        else:

            custom_changes = sum(
                1
                for old, new
                in zip(
                    previous_custom_glyphs,
                    custom_glyphs
                )
                if old != new
            )


        total_custom_changes += (
            custom_changes
        )


        # ====================================================
        # Diagnostic:
        #
        # Count screen-code changes
        # ====================================================

        if (
            previous_screen_codes
            is None
        ):

            screen_changes = (
                CHAR_COUNT
            )


        else:

            screen_changes = sum(
                1
                for old, new
                in zip(
                    previous_screen_codes,
                    screen_codes
                )
                if old != new
            )


        total_screen_changes += (
            screen_changes
        )


        # ====================================================
        # Write 16 custom definitions
        #
        # 80 bytes
        # ====================================================

        for glyph in custom_glyphs:

            output.write(
                pack_custom_glyph(
                    glyph
                )
            )


        # ====================================================
        # Write 80 screen codes
        #
        # 80 bytes
        # ====================================================

        output.write(
            bytes(
                screen_codes
            )
        )


        # ====================================================
        # Write buzzer frequency
        #
        # 2 bytes
        # ====================================================

        frequency = int(
            frame_frequencies[
                output_frame_number
            ]
        )


        output.write(
            struct.pack(
                "<H",
                frequency
            )
        )


        # ====================================================
        # Save state for next frame
        # ====================================================

        previous_custom_glyphs = list(
            custom_glyphs
        )


        previous_screen_codes = list(
            screen_codes
        )


        actual_frames += 1


        # ====================================================
        # Progress
        # ====================================================

        if (
            actual_frames % 100
            == 0
        ):

            average_custom_changes = (
                total_custom_changes
                / actual_frames
            )


            average_screen_changes = (
                total_screen_changes
                / actual_frames
            )


            print(
                f"\r"
                f"Processed "
                f"{actual_frames}/"
                f"{output_frame_count}"
                f" | "
                f"glyph changes "
                f"{average_custom_changes:.1f}/16"
                f" | "
                f"cell changes "
                f"{average_screen_changes:.1f}/80",
                end=""
            )


    # ========================================================
    # Rewrite actual frame count
    # ========================================================

    output.seek(
        8
    )


    output.write(
        struct.pack(
            "<I",
            actual_frames
        )
    )


cap.release()


# ============================================================
# SECTION 31
#
# FINAL STATISTICS
# ============================================================

print()
print()


if actual_frames > 0:

    average_custom_changes = (
        total_custom_changes
        / actual_frames
    )


    average_screen_changes = (
        total_screen_changes
        / actual_frames
    )


else:

    average_custom_changes = 0

    average_screen_changes = 0


print(
    "Finished."
)

print()

print(
    f"Frames:                "
    f"{actual_frames}"
)

print(
    f"Resolution:            "
    f"{WIDTH}x{HEIGHT}"
)

print(
    f"Output FPS:            "
    f"{output_fps:.3f}"
)

print(
    f"ROM glyphs available:  "
    f"{len(BUILTINS)}"
)

print(
    f"Custom glyph slots:    "
    f"{CUSTOM_COUNT}"
)

print(
    f"Bytes/frame:           "
    f"{FRAME_BYTES}"
)

print(
    f"Average glyph changes: "
    f"{average_custom_changes:.2f}/16"
)

print(
    f"Average cell changes:  "
    f"{average_screen_changes:.2f}/80"
)

print(
    f"Output file:           "
    f"{OUTPUT_FILE}"
)

print(
    f"Frame data size:       "
    f"{actual_frames * FRAME_BYTES:,} bytes"
)
