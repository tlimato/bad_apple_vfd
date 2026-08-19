import cv2
import numpy as np
import struct
import mido

from vfd_builtin_font import BUILTINS


# ============================================================
# Configuration
# ============================================================

INPUT_VIDEO = "C:/Users/tylim/Downloads/output_100x28.mp4"
MIDI_FILE = "C:/Users/tylim/Downloads/badapple!!midifull.mid"

OUTPUT_FILE = "badapple_vfd_audio.bin"


# ============================================================
# Display geometry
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


# ============================================================
# Image processing
# ============================================================

THRESHOLD = 128


# ============================================================
# Custom character configuration
# ============================================================

CUSTOM_BASE = 0x80
CUSTOM_COUNT = 16

CUSTOM_BYTES_PER_GLYPH = 5

CUSTOM_DATA_BYTES = (
    CUSTOM_COUNT
    * CUSTOM_BYTES_PER_GLYPH
)


# ============================================================
# Screen data
# ============================================================

SCREEN_DATA_BYTES = CHAR_COUNT


# ============================================================
# MIDI / buzzer configuration
# ============================================================

# Priority order:
#
# 6 = Vocals
# 5 = Synth1
# 4 = Synth2
#
# First active track wins.

MELODY_TRACKS = [
    6,
    5,
    4,
    7,
]


# ------------------------------------------------------------
# MIDI timing offset
#
# Negative = MIDI starts earlier
# Positive = MIDI starts later
# ------------------------------------------------------------

MIDI_OFFSET_SECONDS = 0.0


# ------------------------------------------------------------
# Passive buzzer frequency range
#
# Notes outside this range are shifted by octaves.
# ------------------------------------------------------------

MIN_BUZZER_FREQ = 200
MAX_BUZZER_FREQ = 2000


AUDIO_DATA_BYTES = 2


# ============================================================
# VFP3 frame format
# ============================================================
#
# 80 bytes:
#     16 custom glyphs
#
# 80 bytes:
#     screen character codes
#
# 2 bytes:
#     buzzer frequency
#
# Total:
#     162 bytes/frame
# ============================================================

FRAME_BYTES = (
    CUSTOM_DATA_BYTES
    + SCREEN_DATA_BYTES
    + AUDIO_DATA_BYTES
)


# ============================================================
# Glyph helpers
# ============================================================

def glyph_distance(a, b):
    """
    Number of differing pixels between two 5x7 glyphs.
    """

    return (
        a ^ b
    ).bit_count()


def cell_to_mask(
    bitmap,
    char_x,
    char_y
):
    """
    Convert one 5x7 display cell into a 35-bit integer.

    Ordering matches vfd.define_char():

        P1  -> bit 0
        P2  -> bit 1
        ...
        P35 -> bit 34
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
                    1
                    << bit_index
                )

            bit_index += 1

    return mask


def extract_cells(bitmap):
    """
    Split a 100x28 frame into 80 individual 5x7 cells.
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
# Built-in VFD character matching
# ============================================================

BUILTIN_ITEMS = list(
    BUILTINS.items()
)


def best_builtin(cell):
    """
    Find the closest built-in ROM character.

    Returns:

        character_code,
        pixel_distance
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

            best_distance = (
                distance
            )

            best_code = (
                code
            )

            if distance == 0:
                break

    return (
        best_code,
        best_distance
    )


# ============================================================
# Select 16 custom glyphs
# ============================================================

def select_custom_glyphs(
    cells
):
    """
    Choose the 16 custom glyphs that provide the largest
    reduction in pixel error over the ROM font.
    """

    current_distances = []

    # --------------------------------------------------------
    # Starting error using only ROM characters
    # --------------------------------------------------------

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
    # Only unique frame-cell patterns need consideration
    # --------------------------------------------------------

    candidates = list(
        set(cells)
    )

    selected = []

    # --------------------------------------------------------
    # Greedily choose 16 custom patterns
    # --------------------------------------------------------

    for _ in range(
        CUSTOM_COUNT
    ):

        best_candidate = None
        best_improvement = 0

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

            if (
                improvement
                > best_improvement
            ):

                best_improvement = (
                    improvement
                )

                best_candidate = (
                    candidate
                )

        if best_candidate is None:
            break

        selected.append(
            best_candidate
        )

        # ----------------------------------------------------
        # Update errors with new custom glyph available
        # ----------------------------------------------------

        for i, cell in enumerate(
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
                < current_distances[i]
            ):

                current_distances[i] = (
                    distance
                )

    # --------------------------------------------------------
    # Always output exactly 16 custom glyphs
    # --------------------------------------------------------

    while (
        len(selected)
        < CUSTOM_COUNT
    ):

        selected.append(
            0
        )

    return selected


# ============================================================
# Map cells to ROM/custom character codes
# ============================================================

def assign_screen_codes(
    cells,
    custom_glyphs
):
    """
    Choose the closest available glyph for each of the
    80 display cells.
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
        # Compare against 16 current custom characters
        # ----------------------------------------------------

        for (
            custom_index,
            pattern
        ) in enumerate(
            custom_glyphs
        ):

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
# Pack custom glyph
# ============================================================

def pack_custom_glyph(mask):
    """
    Convert one 35-bit custom glyph into the five-byte
    format expected by the VFD.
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
# MIDI utility
# ============================================================

def print_midi_tracks(
    midi_file
):
    """
    Print MIDI track names and indices.
    """

    midi = mido.MidiFile(
        midi_file
    )

    print()
    print("MIDI tracks:")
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
            name = "(unnamed)"

        print(
            f"    {index}: {name}"
        )

    print()


# ============================================================
# MIDI tempo map
# ============================================================

def build_tempo_map(midi):
    """
    Gather all MIDI tempo changes.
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
        key=lambda event: event[0]
    )

    # Default MIDI tempo:
    # 120 BPM = 500000 us/beat

    if (
        not tempo_events
        or tempo_events[0][0] != 0
    ):

        tempo_events.insert(
            0,
            (
                0,
                500000
            )
        )

    return tempo_events


def tick_to_seconds(
    target_tick,
    ticks_per_beat,
    tempo_events
):
    """
    Convert absolute MIDI ticks into real seconds while
    respecting tempo changes.
    """

    seconds = 0.0

    previous_tick = 0
    current_tempo = 500000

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
# MIDI note -> buzzer frequency
# ============================================================

def midi_note_to_frequency(note):
    """
    Convert MIDI note number to frequency in Hz.

    Move notes by octaves when necessary so that they remain
    inside a useful passive-buzzer frequency range.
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

        frequency *= 2.0

    while (
        frequency
        > MAX_BUZZER_FREQ
    ):

        frequency /= 2.0

    return int(
        round(
            frequency
        )
    )


# ============================================================
# Load priority MIDI melody
# ============================================================

def load_priority_melody_events(
    midi_file,
    track_indices
):
    """
    Combine multiple MIDI tracks with a strict priority order.

    Example:

        [6, 5, 4]

    means:

        Track 6 first
        Track 5 if track 6 has no active note
        Track 4 if tracks 6 and 5 have no active note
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

    # --------------------------------------------------------
    # Validate and extract selected tracks
    # --------------------------------------------------------

    print()
    print("Buzzer melody priorities:")
    print()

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
                f"{track_index} does not exist"
            )

        track = (
            midi.tracks[
                track_index
            ]
        )

        print(
            f"    Priority {priority + 1}: "
            f"track {track_index} - "
            f"{track.name}"
        )

        absolute_tick = 0

        for message in track:

            absolute_tick += (
                message.time
            )

            # ------------------------------------------------
            # Note ON
            # ------------------------------------------------

            if (
                message.type
                == "note_on"
                and message.velocity > 0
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
            # Note OFF
            # ------------------------------------------------

            elif (
                message.type
                == "note_off"
                or (
                    message.type
                    == "note_on"
                    and message.velocity == 0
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
    # Sort all MIDI events chronologically
    # --------------------------------------------------------

    all_events.sort(
        key=lambda event: (
            event[0],
            event[1]
        )
    )

    # --------------------------------------------------------
    # Maintain active notes independently for each track
    # --------------------------------------------------------

    active_notes = {
        track_index: []
        for track_index in track_indices
    }

    output_events = []

    current_frequency = 0

    # --------------------------------------------------------
    # Process combined timeline
    # --------------------------------------------------------

    for (
        event_time,
        priority,
        track_index,
        event_type,
        note
    ) in all_events:

        # ----------------------------------------------------
        # Note begins
        # ----------------------------------------------------

        if event_type == "on":

            # Remove duplicate instance if somehow already
            # active.

            active_notes[
                track_index
            ] = [
                active_note
                for active_note
                in active_notes[
                    track_index
                ]
                if active_note != note
            ]

            # Most recently started note is last.

            active_notes[
                track_index
            ].append(
                note
            )

        # ----------------------------------------------------
        # Note ends
        # ----------------------------------------------------

        else:

            active_notes[
                track_index
            ] = [
                active_note
                for active_note
                in active_notes[
                    track_index
                ]
                if active_note != note
            ]

        # ----------------------------------------------------
        # Find highest-priority track currently playing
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

                # Use the most recently started note from
                # this track.

                selected_note = (
                    notes[-1]
                )

                break

        # ----------------------------------------------------
        # Convert to single passive-buzzer frequency
        # ----------------------------------------------------

        if selected_note is None:

            new_frequency = 0

        else:

            new_frequency = (
                midi_note_to_frequency(
                    selected_note
                )
            )

        # ----------------------------------------------------
        # Only record actual pitch changes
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
# Convert MIDI event stream to one frequency per video frame
# ============================================================

def make_frame_frequencies(
    melody_events,
    frame_count,
    fps
):
    """
    Generate exactly one buzzer frequency for each video frame.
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
# Open video
# ============================================================

cap = cv2.VideoCapture(
    INPUT_VIDEO
)

if not cap.isOpened():

    raise RuntimeError(
        f"Could not open "
        f"{INPUT_VIDEO}"
    )


# ============================================================
# Video timing
# ============================================================

fps = cap.get(
    cv2.CAP_PROP_FPS
)

if (
    fps <= 0
    or fps > 1000
):

    fps = 30.0


reported_frame_count = int(
    cap.get(
        cv2.CAP_PROP_FRAME_COUNT
    )
)

if (
    reported_frame_count <= 0
    or
    reported_frame_count
    > 10_000_000
):

    raise RuntimeError(
        "OpenCV could not determine a valid "
        "video frame count."
    )


print(
    f"Video FPS: "
    f"{fps:.3f}"
)

print(
    f"Video frames: "
    f"{reported_frame_count}"
)


# ============================================================
# Show MIDI tracks
# ============================================================

print_midi_tracks(
    MIDI_FILE
)


# ============================================================
# Build combined buzzer melody
# ============================================================

melody_events = (
    load_priority_melody_events(
        MIDI_FILE,
        MELODY_TRACKS
    )
)


# ============================================================
# Convert MIDI to per-frame buzzer frequencies
# ============================================================

frame_frequencies = (
    make_frame_frequencies(
        melody_events,
        reported_frame_count,
        fps
    )
)


# ============================================================
# MIDI statistics
# ============================================================

nonzero_frequencies = (
    frame_frequencies[
        frame_frequencies > 0
    ]
)


if len(
    nonzero_frequencies
) > 0:

    print(
        f"Buzzer range: "
        f"{nonzero_frequencies.min()}-"
        f"{nonzero_frequencies.max()} Hz"
    )

    audible_frames = int(
        np.count_nonzero(
            frame_frequencies
        )
    )

    audible_percent = (
        audible_frames
        / len(frame_frequencies)
        * 100.0
    )

    print(
        f"Frames with buzzer audio: "
        f"{audible_frames}/"
        f"{len(frame_frequencies)} "
        f"({audible_percent:.1f}%)"
    )

else:

    print(
        "WARNING: MIDI produced no "
        "non-silent buzzer notes."
    )


# ============================================================
# Create VFP3 file
# ============================================================

actual_frames = 0


with open(
    OUTPUT_FILE,
    "wb"
) as output:

    # ========================================================
    # Header
    # ========================================================
    #
    # 0-3:
    #     VFP3
    #
    # 4-5:
    #     width
    #
    # 6-7:
    #     height
    #
    # 8-11:
    #     frame count
    #
    # 12-15:
    #     FPS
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

    # Placeholder frame count
    output.write(
        struct.pack(
            "<I",
            0
        )
    )

    output.write(
        struct.pack(
            "<f",
            fps
        )
    )


    # ========================================================
    # Process each video frame
    # ========================================================

    while True:

        ok, frame = (
            cap.read()
        )

        if not ok:
            break


        # ====================================================
        # Force 100x28
        # ====================================================

        frame = cv2.resize(
            frame,
            (
                WIDTH,
                HEIGHT
            ),
            interpolation=cv2.INTER_AREA
        )


        # ====================================================
        # Grayscale
        # ====================================================

        gray = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2GRAY
        )


        # ====================================================
        # Convert to monochrome
        # ====================================================

        bitmap = (
            gray
            >= THRESHOLD
        )


        # ====================================================
        # Split into 80 5x7 cells
        # ====================================================

        cells = (
            extract_cells(
                bitmap
            )
        )


        # ====================================================
        # Pick 16 custom glyphs
        # ====================================================

        custom_glyphs = (
            select_custom_glyphs(
                cells
            )
        )


        # ====================================================
        # Choose display character for each cell
        # ====================================================

        screen_codes = (
            assign_screen_codes(
                cells,
                custom_glyphs
            )
        )


        # ====================================================
        # Write 16 custom glyphs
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
        # Write 80 screen character codes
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

        if (
            actual_frames
            < len(frame_frequencies)
        ):

            frequency = int(
                frame_frequencies[
                    actual_frames
                ]
            )

        else:

            frequency = 0


        output.write(
            struct.pack(
                "<H",
                frequency
            )
        )


        # ====================================================
        # Finished frame
        # ====================================================

        actual_frames += 1


        if (
            actual_frames % 100
            == 0
        ):

            print(
                f"\rProcessed "
                f"{actual_frames}/"
                f"{reported_frame_count} "
                f"frames",
                end=""
            )


    # ========================================================
    # Update real frame count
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
# Summary
# ============================================================

print()
print()

print(
    "Finished."
)

print(
    f"Frames:          "
    f"{actual_frames}"
)

print(
    f"Resolution:      "
    f"{WIDTH}x{HEIGHT}"
)

print(
    f"FPS:             "
    f"{fps:.3f}"
)

print(
    f"Built-in glyphs: "
    f"{len(BUILTINS)}"
)

print(
    f"Custom glyphs:   "
    f"{CUSTOM_COUNT}"
)

print(
    f"Bytes/frame:     "
    f"{FRAME_BYTES}"
)

print(
    f"Output:          "
    f"{OUTPUT_FILE}"
)

print(
    f"Frame data size: "
    f"{actual_frames * FRAME_BYTES:,} "
    f"bytes"
)