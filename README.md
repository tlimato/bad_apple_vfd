# Bad Apple!! on a 4×20 Character VFD

A hardware/software pipeline for converting video and MIDI data into a format that can be played on a **4×20 character vacuum fluorescent display (VFD)** using a **Raspberry Pi 4B**.

The project demonstrates how a conventional video can be reduced to the extremely limited resolution of a character-based display while taking advantage of both the VFD's built-in character ROM and its **16 programmable custom character slots**.

For this project, the pipeline was used to play **Bad Apple!!** with synchronized simplified audio generated through a passive buzzer.

## Demo

https://github.com/tlimato/bad_apple_vfd/raw/master/videoplayback.mp4

https://github.com/tlimato/bad_apple_vfd/raw/master/videoplayback.mp4

---

# Overview

The complete processing pipeline is:

```text
Bad Apple!! Video
       │
       ▼
Resize to 100×28 pixels
       │
       ▼
Convert to grayscale
       │
       ▼
Threshold into a 1-bit image
       │
       ▼
Split into eighty 5×7 character cells
       │
       ▼
Compare cells against VFD ROM glyphs
       │
       ├───────────────┐
       ▼               │
Select 16 optimal      │
custom glyphs          │
       │               │
       └───────┬───────┘
               ▼
Assign best character code
to each of the 80 cells
               │
               ▼
Process MIDI melody
               │
               ▼
Convert MIDI notes to
buzzer frequencies
               │
               ▼
Synchronize audio data
with video frames
               │
               ▼
Pack everything into
VFP3 binary frames
               │
               ▼
Raspberry Pi 4B
               │
               ▼
8-bit Parallel Interface
               │
               ▼
4×20 Character VFD + Buzzer
```

The goal is not simply to display a heavily downscaled video. Instead, each frame is converted into the best possible approximation using the VFD's available character set.

---

# Hardware

The playback system consists of:

* Raspberry Pi 4B
* 4×20 character VFD
* 8-bit parallel communication interface
* VFD built-in character ROM
* 16 programmable custom character slots
* Passive buzzer for simplified audio playback

A 4×20 character display contains:

```text
20 columns × 4 rows = 80 character cells
```

Each character cell is represented by a 5×7 pixel glyph:

```text
5 pixels wide × 7 pixels high
```

Therefore, the effective pixel resolution of the entire display is:

```text
100 × 28 pixels
```

This resolution becomes the target resolution for the video-processing pipeline.

---

# Repository Contents

```text
Process_Badapple.py
```

The main processing pipeline. It converts the source video and MIDI data into the binary format used during playback.

```text
vfd_builtin_font.py
```

Contains bitmap representations of the VFD's built-in ROM characters. These are used to find the closest existing character for each 5×7 region of a video frame.

```text
output_100x28.mp4
```

The source video prepared at the VFD's effective 100×28 pixel resolution.

```text
badapple!!midifull.mid
```

The MIDI representation of the music used to generate simplified buzzer audio.

```text
badapple_vfd_audio.bin
```

The final generated binary containing frame data and synchronized buzzer frequencies.

```text
videoplayback.mp4
```

A recording of the physical hardware demo.

---

# The Video Pipeline

## 1. Source Video

The pipeline begins with a conventional video file.

The VFD cannot directly display arbitrary pixels. Instead, the image must ultimately be represented using only:

* Built-in ROM characters
* 16 programmable custom characters
* 80 character positions

The first step is therefore reducing the source material to the exact effective resolution of the display.

---

## 2. Resize to 100×28

Each frame is resized to:

```text
100 pixels wide
28 pixels tall
```

This corresponds directly to the physical character grid:

```text
20 character columns × 5 pixels = 100 pixels

4 character rows × 7 pixels = 28 pixels
```

The resulting frame can therefore be divided perfectly into eighty individual 5×7 character regions.

```text
100 × 28 frame
┌──────────────────────────────────────┐
│  5×7 │ 5×7 │ 5×7 │ ... │ 5×7        │
│──────┼─────┼─────┼─────┼─────        │
│  5×7 │ 5×7 │ 5×7 │ ... │ 5×7        │
│──────┼─────┼─────┼─────┼─────        │
│                 ...                  │
│──────┼─────┼─────┼─────┼─────        │
│  5×7 │ 5×7 │ 5×7 │ ... │ 5×7        │
└──────────────────────────────────────┘

        20 columns × 4 rows
```

---

## 3. Convert to Grayscale

The resized frame is converted from its original color representation into grayscale.

Since the VFD pipeline ultimately operates on character pixels rather than full-color video, color information is discarded.

```text
Color Frame
     │
     ▼
Grayscale Frame
```

---

## 4. Convert the Frame to 1-Bit Pixels

The grayscale image is converted into a binary image.

Each pixel becomes either:

```text
0 = off
1 = on
```

The processor supports both fixed and Otsu thresholding.

A fixed threshold is useful when consistent contrast is desired:

```text
pixel >= threshold → on
pixel < threshold  → off
```

The result is a 100×28 one-bit framebuffer.

---

# Converting Pixels into Characters

## 5. Split the Frame into 80 Cells

The 100×28 binary framebuffer is divided into:

```text
20 columns
×
4 rows
=
80 character cells
```

Each cell contains:

```text
5 × 7 = 35 pixels
```

Each 5×7 cell is packed into a 35-bit mask.

Conceptually:

```text
5×7 Pixel Cell

1 1 0 0 1
0 1 0 1 0
1 0 1 0 1
0 1 1 1 0
1 0 1 0 1
0 1 0 1 0
1 1 0 0 1

        │
        ▼

35-bit Character Mask
```

Every video frame therefore produces 80 source character masks.

---

# Using the Built-In VFD Font

## 6. Compare Each Cell Against the ROM Character Set

The VFD already contains a built-in character ROM.

Rather than recreating every character from scratch, the pipeline first attempts to approximate each 5×7 source cell using an existing built-in character.

The comparison uses **Hamming distance**.

For two 35-bit glyphs:

```text
Distance =
number of pixels that differ
```

A lower Hamming distance means the character more closely resembles the source image.

For every source cell:

```text
Source Cell
     │
     ▼
Compare against all ROM glyphs
     │
     ▼
Find lowest Hamming distance
     │
     ▼
Best built-in character
```

This allows existing VFD characters to contribute visual detail without consuming any of the limited custom-character slots.

---

# Custom Character Optimization

## 7. The 16 Custom Glyph Limitation

The VFD provides only:

```text
16 programmable character slots
```

However, a single frame may contain dozens of unique 5×7 pixel patterns.

The pipeline therefore cannot simply assign a custom glyph to every unique pattern.

Instead, it must decide which 16 patterns provide the greatest improvement to the image.

---

## 8. Calculate ROM-Only Error

The algorithm first determines how well the frame can be represented using only the built-in ROM characters.

For each of the 80 cells:

```text
source pattern
      │
      ▼
closest ROM glyph
      │
      ▼
visual error
```

The combined error provides a baseline.

---

## 9. Select the Most Useful Custom Glyphs

The processor examines every unique 5×7 pattern in the frame.

For each candidate pattern, it determines:

```text
How much would this glyph reduce
the total display error?
```

The algorithm repeatedly selects the glyph that produces the greatest overall visual improvement.

The process continues until all 16 custom slots are filled.

The general process is:

```text
Calculate current error
        │
        ▼
Test every unused pattern
        │
        ▼
Measure potential improvement
        │
        ▼
Select best candidate
        │
        ▼
Update current error
        │
        ▼
Repeat until 16 glyphs are selected
```

Patterns used more frequently can also be used as a deterministic tie breaker.

---

# Temporal Glyph Stability

## 10. Preserve Custom Glyph Positions Between Frames

A custom character has a specific character code based on its slot.

For example:

```text
0x80 → Custom Glyph A
0x81 → Custom Glyph B
0x82 → Custom Glyph C
```

If the glyphs were arbitrarily reordered every frame, the VFD would require unnecessary updates and the screen character codes would also change more frequently.

The pipeline therefore attempts to preserve glyph assignments between adjacent frames.

For example:

```text
Previous Frame:

0x80 → A
0x81 → B
0x82 → C


New Frame Requires:

A
C
D


Stable Assignment:

0x80 → A
0x81 → D
0x82 → C
```

This reduces:

* Custom RAM updates
* Character code changes
* Unnecessary data changes between frames

The available glyphs remain optimized for the current frame while their slot assignments remain as stable as possible.

---

# Assigning the Final Display Characters

## 11. Choose the Best Character for Every Cell

Once the 16 custom glyphs have been selected, every source cell is compared against:

```text
All available ROM glyphs
+
All 16 custom glyphs
```

The character with the smallest Hamming distance is selected.

Each frame therefore becomes:

```text
80 character codes
```

arranged as:

```text
20 columns × 4 rows
```

The VFD no longer needs the original pixel data. It only needs the character code for each screen position and the definitions of the custom glyphs.

---

# MIDI and Audio Pipeline

The project also generates synchronized simplified audio for a passive buzzer.

A buzzer cannot reproduce the full audio track, so the soundtrack is reduced to a sequence of frequencies.

---

## 12. Load MIDI Data

The MIDI file is loaded and its tracks are inspected.

Several tracks are selected as melody candidates with a priority order.

The configured priority is:

```text
1. Vocals
2. Synth 1
3. Synth 2
4. Guitar
```

When multiple tracks contain active notes, the highest-priority active track determines the buzzer frequency.

---

## 13. Build a Tempo Map

MIDI timing is represented in ticks rather than directly in seconds.

The processor builds a tempo map from all tempo-change events.

This allows MIDI positions to be converted accurately into real time.

```text
MIDI Tick Position
        │
        ▼
Tempo Map
        │
        ▼
Seconds
```

---

## 14. Convert MIDI Notes to Frequencies

The selected MIDI note is converted to a frequency using the standard musical relationship:

```text
f = 440 × 2^((note - 69) / 12)
```

Because the passive buzzer has a useful frequency range, notes outside the desired range are shifted by octaves.

The configured range is approximately:

```text
200 Hz – 2000 Hz
```

This produces a frequency suitable for PWM-driven buzzer playback.

---

## 15. Synchronize Audio with Video Frames

The final audio representation contains one frequency value for every video frame.

Conceptually:

```text
Frame 0 → 440 Hz
Frame 1 → 440 Hz
Frame 2 → 440 Hz
Frame 3 → 0 Hz
Frame 4 → 523 Hz
```

Using the video frame rate allows the visual and audio data to remain synchronized.

---

# Binary Output Format

## 16. Create the VFP3 File

The final processed output is written to a custom binary format.

The file begins with a header containing metadata.

```text
VFP3 Header
├── Magic: "VFP3"
├── Width: 100
├── Height: 28
├── Frame Count
└── Frames Per Second
```

---

## 17. Frame Format

Every frame contains:

```text
Bytes 0–79
16 custom glyphs
16 × 5 bytes
= 80 bytes


Bytes 80–159
80 screen character codes
= 80 bytes


Bytes 160–161
Buzzer frequency
uint16
= 2 bytes
```

Total:

```text
162 bytes per frame
```

The final structure is therefore:

```text
┌─────────────────────────────────────────┐
│                 VFP3 Header             │
└─────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────┐
│ Frame 0                                │
│                                         │
│ 80 bytes Custom Glyph Data              │
│ 80 bytes Screen Character Codes         │
│  2 bytes Buzzer Frequency               │
└─────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────┐
│ Frame 1                                │
│                                         │
│ 80 bytes Custom Glyph Data              │
│ 80 bytes Screen Character Codes         │
│  2 bytes Buzzer Frequency               │
└─────────────────────────────────────────┘
                    │
                   ...
```

---

# Playback Pipeline

Once the binary file has been generated, the processing-heavy work is complete.

The Raspberry Pi only needs to perform playback.

The playback system:

1. Reads the VFP3 header.
2. Reads one frame at a time.
3. Updates the VFD's custom character memory.
4. Writes the 80 character codes to the display.
5. Sets the buzzer frequency for that frame.
6. Waits for the frame duration.
7. Repeats until the animation is complete.

The hardware pipeline is:

```text
badapple_vfd_audio.bin
        │
        ▼
Raspberry Pi 4B
        │
        ├───────────────► Passive Buzzer
        │                     │
        │                     ▼
        │               Simplified Audio
        │
        ▼
8-Bit Parallel Interface
        │
        ▼
4×20 Character VFD
        │
        ▼
Bad Apple!! Animation
```

---

# Why This Approach?

A character VFD is not a framebuffer display.

The display cannot simply receive:

```text
100 × 28 pixels
```

Instead, every frame must be represented using a very constrained character system.

This project treats the problem as a character approximation and optimization problem.

For every frame, the processor asks:

> Which 16 programmable glyphs, combined with the built-in ROM font, produce the closest possible approximation to this image?

The result allows a full animation to be represented on hardware originally designed primarily for displaying text.

---

# Technologies Used

* Python
* OpenCV
* NumPy
* Mido
* Raspberry Pi GPIO
* 8-bit parallel communication
* PWM audio generation
* Custom binary serialization
* VFD programmable character memory

---

# Pipeline Summary

```text
Video
  │
  ▼
Resize to 100×28
  │
  ▼
Grayscale
  │
  ▼
1-bit thresholding
  │
  ▼
80 × 5×7 cells
  │
  ├──► Compare against ROM glyphs
  │
  └──► Select 16 optimal custom glyphs
              │
              ▼
       Assign best character
       to every screen cell
              │
              ▼
            80 codes
              │
              │
MIDI ─────────┤
              │
              ▼
       MIDI note frequencies
              │
              ▼
        VFP3 Binary File
              │
              ▼
        Raspberry Pi 4B
              │
              ▼
       8-bit Parallel VFD
              │
              ▼
        Animated Bad Apple!!
```

---

# License

This project is released under the MIT License.
