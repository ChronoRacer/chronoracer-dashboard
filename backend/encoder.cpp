#include <gpiod.h>
#include <poll.h>
#include <iostream>
#include <chrono>
#include <thread>
#include <cstdlib>

using namespace std;

int main() {
    // --- Configuration ---
    const char* chipname = "gpiochip0";
    int lineA_num = 23; // Encoder channel A (GPIO 23)
    int lineB_num = 25; // Encoder channel B (GPIO 25)

    // --- Open GPIO Chip ---
    gpiod_chip* chip = gpiod_chip_open_by_name(chipname);
    if (!chip) {
        cerr << "Failed to open chip " << chipname << endl;
        return EXIT_FAILURE;
    }

    // --- Get the Lines ---
    gpiod_line* lineA = gpiod_chip_get_line(chip, lineA_num);
    gpiod_line* lineB = gpiod_chip_get_line(chip, lineB_num);
    if (!lineA || !lineB) {
        cerr << "Failed to get one or both GPIO lines." << endl;
        gpiod_chip_close(chip);
        return EXIT_FAILURE;
    }

    // --- Request Events on Both Lines (Both Edges) ---
    // The convenience function gpiod_line_request_both_edges_events()
    // requests events on both rising and falling edges.
    if (gpiod_line_request_both_edges_events(lineA, "encoder") < 0) {
        cerr << "Failed to request events for lineA" << endl;
        gpiod_chip_close(chip);
        return EXIT_FAILURE;
    }
    if (gpiod_line_request_both_edges_events(lineB, "encoder") < 0) {
        cerr << "Failed to request events for lineB" << endl;
        gpiod_chip_close(chip);
        return EXIT_FAILURE;
    }

    // --- Get the File Descriptors for Polling ---
    int fdA = gpiod_line_event_get_fd(lineA);
    int fdB = gpiod_line_event_get_fd(lineB);

    struct pollfd fds[2];
    fds[0].fd = fdA;
    fds[0].events = POLLIN;
    fds[1].fd = fdB;
    fds[1].events = POLLIN;

    // --- Read the Initial Encoder State ---
    int valA = gpiod_line_get_value(lineA);
    int valB = gpiod_line_get_value(lineB);
    int last_state = (valA << 1) | valB;
    long encoder_position = 0;

    cout << "Starting encoder monitoring. Press Ctrl+C to exit." << endl;

    // --- Main Loop ---
    while (true) {
        // Poll for events on both lines with a timeout of 1 ms.
        int ret_poll = poll(fds, 2, 1);
        if (ret_poll < 0) {
            cerr << "Poll error." << endl;
            break;
        }
        if (ret_poll > 0) {
            // Check each file descriptor for an event.
            for (int i = 0; i < 2; i++) {
                if (fds[i].revents & POLLIN) {
                    // Read the event from the corresponding line.
                    struct gpiod_line_event event;
                    int ret_event = 0;
                    if (i == 0) {
                        ret_event = gpiod_line_event_read(lineA, &event);
                    } else {
                        ret_event = gpiod_line_event_read(lineB, &event);
                    }
                    if (ret_event < 0) {
                        cerr << "Error reading event." << endl;
                        continue;
                    }
                    // Immediately read the current state of both lines.
                    valA = gpiod_line_get_value(lineA);
                    valB = gpiod_line_get_value(lineB);
                    int new_state = (valA << 1) | valB;

                    // Combine the previous and current states into a 4-bit transition.
                    int transition = (last_state << 2) | new_state;

                    // Quadrature decoding:
                    // Clockwise transitions: 0b0001, 0b0111, 0b1110, 0b1000
                    if (transition == 0b0001 || transition == 0b0111 ||
                        transition == 0b1110 || transition == 0b1000) {
                        encoder_position++;
                    }
                    // Counter-clockwise transitions: 0b0010, 0b1011, 0b1101, 0b0100
                    else if (transition == 0b0010 || transition == 0b1011 ||
                             transition == 0b1101 || transition == 0b0100) {
                        encoder_position--;
                    }
                    last_state = new_state; // Update the last known state

                    // Print the updated encoder position.
                    cout << "Encoder Position: " << encoder_position << endl;
                }
            }
        }
        // Sleep briefly to yield CPU (100 microseconds).
        std::this_thread::sleep_for(std::chrono::microseconds(100));
    }

    // --- Cleanup ---
    gpiod_line_release(lineA);
    gpiod_line_release(lineB);
    gpiod_chip_close(chip);

    return EXIT_SUCCESS;
}
