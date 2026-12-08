import os
import shutil
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Wedge
from PIL import Image

# 1. Setup paths
os.makedirs('frames_audio', exist_ok=True)

# 2. DDS Parameters
N_bits = 32
max_val = 2**N_bits # 4,294,967,296
f_s = 48000        # 48 kHz
f_out = 440        # A4 (440 Hz)
M = 39370534       # Frequency Tuning Word (Hex: 0x0258BF26)
num_steps = 110    # ~1 complete cycle of 440 Hz

# Generate phase accumulator values
phases = []
curr_phase = 0
for i in range(num_steps + 1):
    phases.append(curr_phase)
    curr_phase = (curr_phase + M) % max_val

# Step through every 3rd sample to speed up rendering (creates ~37 smooth frames)
frame_indices = list(range(0, num_steps + 1, 3))
if num_steps not in frame_indices:
    frame_indices.append(num_steps)

# 3. Generate frames
frame_files = []
for idx, frame in enumerate(frame_indices):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5.5), dpi=90)
    fig.patch.set_facecolor('#ffffff')
    
    # Trebuchet MS typography
    plt.rcParams['font.family'] = 'sans-serif'
    plt.rcParams['font.sans-serif'] = ['Trebuchet MS', 'DejaVu Sans', 'Arial']
    
    # Main Figure Title
    fig.suptitle("DDS Phase Accumulator: 440 Hz (A4) Audio Generation", 
                 fontsize=15, fontweight='bold', color='#1a1a1a', fontfamily='Trebuchet MS', y=0.96)
    
    # --- LEFT PANEL: 32-Bit Phase Wheel ---
    ax1.set_aspect('equal')
    ax1.axis('off')
    
    # Draw phase ring
    ax1.add_patch(Circle((0, 0), 1.0, fill=False, color='#2c3e50', linewidth=3, zorder=1))
    ax1.add_patch(Circle((0, 0), 0.05, fill=True, color='#2c3e50', zorder=5))
    
    # Hex ticks around the 32-bit wheel
    ticks = [
        (0, "0x00000000"),
        (max_val // 4, "0x40000000"),
        (max_val // 2, "0x80000000"),
        (3 * max_val // 4, "0xC0000000")
    ]
    for tick_val, label in ticks:
        angle = 2 * np.pi * tick_val / max_val
        x_start, y_start = 1.0 * np.cos(angle), 1.0 * np.sin(angle)
        x_end, y_end = 0.90 * np.cos(angle), 0.90 * np.sin(angle)
        ax1.plot([x_start, x_end], [y_start, y_end], color='#2c3e50', linewidth=2)
        
        tx, ty = 1.15 * np.cos(angle), 1.15 * np.sin(angle)
        ax1.text(tx, ty, label, ha='center', va='center', fontsize=9, fontweight='bold', color='#2c3e50', fontfamily='Trebuchet MS')
        
    for sub_tick in range(16):
        if sub_tick % 4 != 0:
            angle = 2 * np.pi * sub_tick / 16
            ax1.plot([1.0 * np.cos(angle), 0.95 * np.cos(angle)], 
                     [1.0 * np.sin(angle), 0.95 * np.sin(angle)], color='#7f8c8d', linewidth=1)

    # Current Phase angle
    current_p = phases[frame]
    angle = 2 * np.pi * current_p / max_val
    dx, dy = np.cos(angle), np.sin(angle)
    
    # Step increment wedge
    if idx > 0:
        prev_frame = frame_indices[idx-1]
        prev_p = phases[prev_frame]
        prev_angle = 2 * np.pi * prev_p / max_val
        
        angle_deg = np.degrees(angle)
        prev_angle_deg = np.degrees(prev_angle)
        if angle_deg < prev_angle_deg:
            angle_deg += 360
            
        wedge = Wedge((0, 0), 1.0, prev_angle_deg, angle_deg, width=0.15, 
                      facecolor='#2ecc71', alpha=0.25, zorder=0)
        ax1.add_patch(wedge)
        ax1.plot([0, np.cos(prev_angle)], [0, np.sin(prev_angle)], color='#95a5a6', linestyle='--', linewidth=1.2)
        
    # Red phase arrow
    ax1.annotate('', xy=(dx * 0.94, dy * 0.94), xytext=(0, 0),
                 arrowprops=dict(facecolor='#e74c3c', edgecolor='#c0392b', shrink=0, width=2.5, headwidth=8, zorder=4))
    
    # Information HUD
    dac_val = int(round(32767 * np.sin(angle)))
    info_text = (
        f"Clock Cycle: n = {frame}\n"
        f"Sample Rate (fs): {f_s:,} Hz\n"
        f"Note Frequency: {f_out} Hz (A4)\n"
        f"Tuning Word (M): {M:,}\n"
        f"                 (0x{M:08X})\n"
        f"Accumulator: 32-Bit\n"
        f"Phase State: 0x{current_p:08X}\n"
        f"16-bit Signed Audio: {dac_val:+d}"
    )
    ax1.text(-1.38, -1.35, info_text, fontsize=9.2, fontweight='semibold', family='Trebuchet MS',
             bbox=dict(boxstyle="round,pad=0.5", facecolor='#f8f9fa', edgecolor='#bdc3c7', alpha=0.9))
    
    ax1.set_xlim(-1.45, 1.45)
    ax1.set_ylim(-1.45, 1.45)
    ax1.set_title("32-Bit Phase Wheel", fontsize=11.5, fontweight='bold', color='#2c3e50', pad=10, fontfamily='Trebuchet MS')

    # --- RIGHT PANEL: 16-Bit Audio Output ---
    x_all = np.arange(num_steps + 1)
    y_all = np.array([int(round(32767 * np.sin(2 * np.pi * p / max_val))) for p in phases])
    
    # 16-bit limits lines
    ax2.axhline(0, color='#cbd5e1', linestyle='-', linewidth=0.8, zorder=0)
    ax2.axhline(32767, color='#e74c3c', linestyle=':', alpha=0.4, label='16-bit Max (32767)')
    ax2.axhline(-32768, color='#e74c3c', linestyle=':', alpha=0.4, label='16-bit Min (-32768)')
    
    # Wave guide
    ax2.plot(x_all, y_all, color='#e2e8f0', linestyle=':', linewidth=1.5, zorder=1)
    
    # Plot historical steps
    history_x = [f for f in frame_indices if f <= frame]
    history_y = [y_all[f] for f in history_x]
    
    if len(history_x) > 0:
        ax2.step(history_x, history_y, where='mid', color='#3498db', linewidth=2, zorder=2, label='16-bit DAC Output')
        ax2.scatter(history_x, history_y, color='#2980b9', s=20, zorder=3)
        
    ax2.scatter(frame, y_all[frame], color='#e74c3c', edgecolor='#c0392b', s=80, linewidths=1.5, zorder=4)
    ax2.axvline(frame, color='#e74c3c', linestyle='--', alpha=0.4, zorder=1)
    
    ax2.set_xlim(-2, num_steps + 2)
    ax2.set_ylim(-36000, 36000)
    ax2.set_xlabel(f"Sample index (n)  [@ {f_s/1000:.1f} kHz]", fontsize=10.5, fontweight='semibold', color='#2c3e50', labelpad=8, fontfamily='Trebuchet MS')
    ax2.set_ylabel("16-Bit Signed Amplitude", fontsize=10.5, fontweight='semibold', color='#2c3e50', labelpad=8, fontfamily='Trebuchet MS')
    ax2.set_title("16-Bit Audio Output (440 Hz Waveform)", fontsize=11.5, fontweight='bold', color='#2c3e50', pad=10, fontfamily='Trebuchet MS')
    
    ax2.set_yticks([-32768, -16384, 0, 16384, 32767])
    ax2.tick_params(colors='#2c3e50', labelsize=8.5)
    ax2.grid(True, linestyle='--', alpha=0.25)
    ax2.legend(loc='upper right', fontsize=8)
    
    plt.tight_layout(rect=[0, 0, 1, 0.93])
    
    fn = f'frames_audio/frame_{idx:03d}.png'
    plt.savefig(fn, dpi=90)
    plt.close()
    frame_files.append(fn)

# 4. Save to GIF
images = [Image.open(f) for f in frame_files]
output_gif_audio = 'dds_440hz_32bit_16bit_audio.gif'
images[0].save(
    output_gif_audio,
    save_all=True,
    append_images=images[1:],
    optimize=True,
    duration=250, 
    loop=0
)

# Clean up
shutil.rmtree('frames_audio')
