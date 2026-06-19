"""
heater_control.py

Predictive ON/OFF heater control for relay-based sample and coil heaters.

This file is designed as a drop-in replacement for the existing heater module.
It keeps the same public API:
    - HEATER_ON
    - HEATER_OFF
    - HeaterController
    - HeaterController.update(current_temp, required_temp)

No changes are required in integrate.py.

Key improvements:
1. One controller implementation works for both SAMPLE_HEATER and COIL_HEATER.
2. Filtered rate estimation with clamping and deadband.
3. Predictive early cut-off to reduce overshoot.
4. Hysteresis-based re-enable.
5. Minimum hold time to reduce rapid ON/OFF chatter.
6. Per-heater default tuning while still allowing constructor overrides.
"""

from collections import deque
from typing import Deque
import time
from datetime import datetime


HEATER_ON = True
HEATER_OFF = False


class HeaterController:
    """
    Predictive ON/OFF heater controller for relay-based heating.

    This controller is suitable for systems where:
    - Heater is controlled only through relay ON/OFF
    - Temperature continues to rise after heater turns OFF
    - Small sensor noise should not cause relay chatter

    The controller supports both SAMPLE_HEATER and COIL_HEATER with
    different default tuning values, while preserving constructor
    compatibility with the existing code.
    """

    def __init__(
        self,
        name: str = "Heater",
        history_length: int = 3,
        k_predict_sec: float = 100.0,
        hysteresis: float = 0.5,
        min_early_margin: float = 0.2,
        max_early_cut: float = 5.0,
    ) -> None:
        """
        Initialize heater controller.

        Args:
            name:
                Heater/controller name. Used for logging and default tuning.
            history_length:
                Number of recent temperature samples to store.
            k_predict_sec:
                Predictive constant controlling early cut-off.
            hysteresis:
                Temperature drop below target required before heater turns ON again.
            min_early_margin:
                Minimum margin before target to force heater OFF.
            max_early_cut:
                Maximum allowed early cut-off below target.
        """
        self.name = name.strip().upper()
        self.temp_history: Deque[float] = deque(maxlen=max(3, int(history_length)))
        self.heater_state: bool = HEATER_OFF

        # Filter state
        self.filtered_rate = 0.0

        # Minimum relay state hold time support
        self.last_state_change_time = time.monotonic()

        # Start with constructor values, then apply per-heater defaults
        self.k_predict_sec = float(k_predict_sec)
        self.hysteresis = float(hysteresis)
        self.min_early_margin = float(min_early_margin)
        self.max_early_cut = float(max_early_cut)

        # Additional internal tuning defaults
        self.rate_alpha = 0.25
        self.rate_deadband = 0.004
        self.startup_margin = 1.0
        self.min_hold_sec = 3.0

        self._apply_name_based_defaults()

    def _apply_name_based_defaults(self) -> None:
        """
        Apply default tuning based on heater name.

        Existing constructor values from integrate.py are preserved when they
        are intentionally passed there. This helper mainly adds internal
        tuning for rate filtering and hold timing.
        """
        if self.name == "SAMPLE_HEATER":
            # Sample heater is slower and usually stores more heat.
            self.rate_alpha = 0.20
            self.rate_deadband = 0.003
            self.min_hold_sec = 8.0
            self.startup_margin = max(self.hysteresis, 0.8)
        elif self.name == "COIL_HEATER":
            # Coil heater is faster and benefits from slightly quicker response.
            self.rate_alpha = 0.30
            self.rate_deadband = 0.005
            self.min_hold_sec = 4.0
            self.startup_margin = max(self.hysteresis, 0.8)
        else:
            self.rate_alpha = 0.25
            self.rate_deadband = 0.004
            self.min_hold_sec = 5.0
            self.startup_margin = max(self.hysteresis, 1.0)

    def update(self, current_temp: float, required_temp: float) -> bool:
        """
        Update controller state and decide heater ON/OFF.

        Args:
            current_temp:
                Current measured temperature in degree Celsius.
            required_temp:
                Required target temperature in degree Celsius.

        Returns:
            True if heater should be ON, otherwise False.
        """
        current_temp = float(current_temp)
        required_temp = float(required_temp)

        self.temp_history.append(current_temp)

        if len(self.temp_history) < self.temp_history.maxlen:
            self.heater_state = self._startup_decision(
                current_temp=current_temp,
                required_temp=required_temp,
            )
            self._log_state(
                current_temp=current_temp,
                rate=0.0,
                predicted_off_temp=required_temp - self.min_early_margin,
            )
            return self.heater_state

        rate = self._calculate_rising_rate()

        predicted_off_temp = self._calculate_predicted_off_temp(
            required_temp=required_temp,
            rate=rate,
        )

        now_time = time.monotonic()

        # Hard stop at target
        if current_temp >= required_temp:
            self._set_heater_state(HEATER_OFF, now_time)
            self._log_state(current_temp=current_temp, rate=rate, predicted_off_temp=predicted_off_temp)
            return self.heater_state

        # OFF decision while heating
        if self.heater_state == HEATER_ON:
            if current_temp >= predicted_off_temp:
                if self._can_change_state(now_time):
                    self._set_heater_state(HEATER_OFF, now_time)

            self._log_state(current_temp=current_temp, rate=rate, predicted_off_temp=predicted_off_temp)
            return self.heater_state

        # ON decision while cooling
        turn_on_temp = required_temp - self.hysteresis
        if current_temp <= turn_on_temp:
            if self._can_change_state(now_time):
                self._set_heater_state(HEATER_ON, now_time)

        self._log_state(current_temp=current_temp, rate=rate, predicted_off_temp=predicted_off_temp)
        return self.heater_state

    def _startup_decision(self, current_temp: float, required_temp: float) -> bool:
        """
        Provide initial heater decision before enough samples are collected.

        Args:
            current_temp:
                Current measured temperature.
            required_temp:
                Required target temperature.

        Returns:
            True if heater should be ON, otherwise False.
        """
        if current_temp < (required_temp - self.startup_margin):
            return HEATER_ON
        return HEATER_OFF

    def _calculate_rising_rate(self) -> float:
        """
        Calculate filtered temperature rise rate.

        Returns:
            Filtered temperature rise rate in degree Celsius per sample interval.
        """
        old_temp = self.temp_history[0]
        new_temp = self.temp_history[-1]
        interval_count = len(self.temp_history) - 1

        if interval_count <= 0:
            return 0.0

        raw_rate = (new_temp - old_temp) / float(interval_count)

        # Clamp unrealistic spikes/noise bursts
        if raw_rate > 0.2:
            raw_rate = 0.2
        elif raw_rate < -0.2:
            raw_rate = -0.2

        # Low-pass filter
        self.filtered_rate = (
            self.rate_alpha * raw_rate
            + (1.0 - self.rate_alpha) * self.filtered_rate
        )

        # Deadband close to zero to reduce chatter
        if abs(self.filtered_rate) < self.rate_deadband:
            self.filtered_rate = 0.0

        return self.filtered_rate

    def _calculate_predicted_off_temp(self, required_temp: float, rate: float) -> float:
        """
        Calculate predicted heater OFF temperature.

        Args:
            required_temp:
                Target temperature.
            rate:
                Filtered temperature rise rate.

        Returns:
            Predicted OFF temperature in degree Celsius.
        """
        # If temperature is not meaningfully rising, do not cut too early.
        if rate <= 0.0:
            predicted_off_temp = required_temp - self.min_early_margin
        else:
            predicted_rise = self.k_predict_sec * rate

            if predicted_rise < self.min_early_margin:
                predicted_rise = self.min_early_margin
            elif predicted_rise > self.max_early_cut:
                predicted_rise = self.max_early_cut

            predicted_off_temp = required_temp - predicted_rise

        min_off_temp = required_temp - self.max_early_cut
        max_off_temp = required_temp - self.min_early_margin

        if predicted_off_temp < min_off_temp:
            predicted_off_temp = min_off_temp
        elif predicted_off_temp > max_off_temp:
            predicted_off_temp = max_off_temp

        return predicted_off_temp

    def _can_change_state(self, now_time: float) -> bool:
        """
        Check whether relay state is allowed to change.

        Args:
            now_time:
                Current monotonic time in seconds.

        Returns:
            True if enough hold time has elapsed, else False.
        """
        return (now_time - self.last_state_change_time) >= self.min_hold_sec

    def _set_heater_state(self, new_state: bool, now_time: float) -> None:
        """
        Update heater state and remember transition time.

        Args:
            new_state:
                Desired heater state.
            now_time:
                Current monotonic time in seconds.
        """
        if self.heater_state != new_state:
            self.heater_state = new_state
            self.last_state_change_time = now_time

    def _log_state(self, current_temp: float, rate: float, predicted_off_temp: float) -> None:
        """
        Print controller state in the same style used by the current project.

        Args:
            current_temp:
                Current measured temperature.
            rate:
                Filtered rise rate.
            predicted_off_temp:
                Predicted temperature where heater should turn OFF.
        """
        print(
            f"name={self.name}, "
            f"temp={current_temp:.2f}, "
            f"rate={rate:.3f}, "
            f"predicted_off={predicted_off_temp:.2f}, "
            f"heater={'ON' if self.heater_state else 'OFF'}"
        )


class HeaterController2:
    """
    Predictive ON/OFF heater controller for relay-based heating.

    Suitable for systems where:
    - Heater output is controlled only through relay ON/OFF.
    - Temperature continues rising for some time after heater turns OFF.
    - Sensor noise should not cause relay chatter.

    The controller supports both SAMPLE_HEATER and COIL_HEATER with different
    default internal tuning values, while preserving constructor compatibility
    with existing project code.
    """

    def __init__(
        self,
        name: str = "Heater",
        history_length: int = 3,
        k_predict_sec: float = 1.0,
        hysteresis: float = 0.5,
        min_early_margin: float = 16.0,
        max_early_cut: float = 30.0,
    ) -> None:
        """
        Initialize the heater controller.

        Args:
            name:
                Heater/controller name. Usually SAMPLE_HEATER or COIL_HEATER.
            history_length:
                Number of recent temperature samples used for rate estimation.
                Minimum effective value is 3.
            k_predict_sec:
                Prediction gain. Higher values cut OFF earlier when temperature
                is rising quickly.
            hysteresis:
                Temperature drop below target before heater is allowed ON again.
            min_early_margin:
                Minimum early OFF margin below the target temperature.
            max_early_cut:
                Maximum early OFF margin below the target temperature.
        """
        try:
            print(f"[heater_control_Algorithm] INIT: Creating controller for {name}")
            
            # Normalize heater name. This is used only for tuning/logging.
            self.name = str(name).strip().upper() if name is not None else "HEATER"

            # Store recent temperatures. At least 3 samples are required to get
            # a useful slope/rate calculation.
            safe_history_length = max(3, int(history_length))
            self.temp_history: Deque[float] = deque(maxlen=safe_history_length)
            print(f"[heater_control_Algorithm] INIT: history_length={safe_history_length}")

            # Current controller output state. Actual relay control is done by
            # the caller using this returned state.
            self.heater_state: bool = HEATER_OFF

            # Filtered temperature rise rate. Unit is degree Celsius per update
            # interval, not degree Celsius per second.
            self.filtered_rate = 0.0

            # Timestamp of last state transition. Used to enforce minimum relay
            # hold time and avoid rapid ON/OFF chatter.
            self.last_state_change_time = time.monotonic()

            # User-provided tuning values. Clamp invalid/unsafe values below.
            self.k_predict_sec = max(0.0, float(k_predict_sec))
            self.hysteresis = max(0.0, float(hysteresis))
            self.min_early_margin = max(0.0, float(min_early_margin))
            self.max_early_cut = max(self.min_early_margin, float(max_early_cut))
            
            print(f"[heater_control_Algorithm] INIT: tuning_params - k_predict_sec={self.k_predict_sec:.2f}, "
                  f"hysteresis={self.hysteresis:.2f}, min_early_margin={self.min_early_margin:.2f}, "
                  f"max_early_cut={self.max_early_cut:.2f}")

            # Internal defaults. These are adjusted in _apply_name_based_defaults().
            self.rate_alpha = 0.20
            self.rate_deadband = 0.003
            self.min_hold_sec = 0.5
            self.startup_margin = 12.0
            self.predictive_off_fired = False  # Track if predictive off has been triggered
            self._apply_name_based_defaults()

        except Exception as exc:
            print(f"[heater_control_Algorithm] ERROR: HeaterController initialization failed: {exc}")
            self.name = "HEATER"
            self.temp_history = deque(maxlen=3)
            self.heater_state = HEATER_OFF
            self.filtered_rate = 0.0
            self.last_state_change_time = time.monotonic()
            self.k_predict_sec = 1.0
            self.hysteresis = 0.5
            self.min_early_margin = 12.0
            self.max_early_cut = 30.0
            self.rate_alpha = 0.25
            self.rate_deadband = 0.004
            self.startup_margin = 12.0
            self.min_hold_sec = 0.5
            self.predictive_off_fired = False

    def _apply_name_based_defaults(self) -> None:
        """
        Apply internal tuning based on heater name.

        Returns:
            None
        """
        try:
            print(f"[heater_control_Algorithm] TUNING: Applying defaults for {self.name}")
            if self.name == "SAMPLE_HEATER":
                # Sample heater - extreme tuning for 10-12°C overshoot
                self.rate_alpha = 0.20
                self.rate_deadband = 0.003
                self.min_hold_sec = 15.0
                self.startup_margin = max(self.hysteresis, 16.0)
                print(f"[heater_control_Algorithm] TUNING: SAMPLE_HEATER defaults - rate_alpha={self.rate_alpha}, "
                      f"rate_deadband={self.rate_deadband}, min_hold_sec={self.min_hold_sec}, "
                      f"startup_margin={self.startup_margin}")

            elif self.name == "COIL_HEATER":
                # Coil heater is usually faster, so allow quicker response.
                self.rate_alpha = 0.30
                self.rate_deadband = 0.005
                self.min_hold_sec = 0.5
                self.startup_margin = max(self.hysteresis, 0.8)
                print(f"[heater_control_Algorithm] TUNING: COIL_HEATER defaults - rate_alpha={self.rate_alpha}, "
                      f"rate_deadband={self.rate_deadband}, min_hold_sec={self.min_hold_sec}, "
                      f"startup_margin={self.startup_margin}")

            else:
                # Generic safe defaults for unknown heater names.
                self.rate_alpha = 0.25
                self.rate_deadband = 0.004
                self.min_hold_sec = 0.5
                self.startup_margin = max(self.hysteresis, 1.0)
                print(f"[heater_control_Algorithm] TUNING: Generic defaults - rate_alpha={self.rate_alpha}, "
                      f"rate_deadband={self.rate_deadband}, min_hold_sec={self.min_hold_sec}, "
                      f"startup_margin={self.startup_margin}")

        except Exception as exc:
            print(f"[heater_control_Algorithm] ERROR: Failed to apply heater defaults: {exc}")
            self.rate_alpha = 0.25
            self.rate_deadband = 0.004
            self.min_hold_sec = 0.5
            self.startup_margin = max(getattr(self, "hysteresis", 0.5), 1.0)

    def update(self, current_temp: float, required_temp: float) -> bool:
        """
        Update controller state and decide whether heater should be ON or OFF.

        Args:
            current_temp:
                Current measured temperature in degree Celsius.
            required_temp:
                Target temperature in degree Celsius.

        Returns:
            True  -> heater should be ON.
            False -> heater should be OFF.
        """
        try:
            print(f"[heater_control_Algorithm] {datetime.now()} UPDATE_CALL: name={self.name}, current_temp={current_temp:.2f}, required_temp={required_temp:.2f}")
            
            current_temp = float(current_temp)
            required_temp = float(required_temp)

            # Safety rule: if target is invalid or below/at current temperature,
            # heater must not be ON.
            if required_temp <= 0.0:
                print(f"[heater_control_Algorithm] SAFETY: required_temp<=0, forcing OFF")
                self._set_heater_state(HEATER_OFF, time.monotonic())
                self._log_state(current_temp=current_temp, rate=0.0, predicted_off_temp=required_temp)
                return self.heater_state

            self.temp_history.append(current_temp)
            print(f"[heater_control_Algorithm] HISTORY: temp_history_size={len(self.temp_history)}/{self.temp_history.maxlen}, "
                  f"history_data={list(self.temp_history)}")

            # During startup, enough samples are not available for prediction.
            # Use a simple margin-based decision.
            if len(self.temp_history) < self.temp_history.maxlen:
                print(f"[heater_control_Algorithm] STARTUP_MODE: Insufficient history ({len(self.temp_history)}<{self.temp_history.maxlen})")
                new_state = self._startup_decision(
                    current_temp=current_temp,
                    required_temp=required_temp,
                )
                self._set_heater_state(new_state, time.monotonic())
                self._log_state(
                    current_temp=current_temp,
                    rate=0.0,
                    predicted_off_temp=required_temp - self.min_early_margin,
                )
                return self.heater_state

            rate = self._calculate_rising_rate()
            predicted_off_temp = self._calculate_predicted_off_temp(
                required_temp=required_temp,
                rate=rate,
            )
            now_time = time.monotonic()
            
            print(f"[heater_control_Algorithm] CALCULATION: rate={rate:.4f}, predicted_off_temp={predicted_off_temp:.2f}")

            # Absolute safety cut-off. Do not wait for hold time once target is
            # reached or exceeded.
            if current_temp >= required_temp:
                print(f"[heater_control_Algorithm] SAFETY_CUTOFF: current_temp({current_temp:.2f}) >= required_temp({required_temp:.2f}), forcing OFF")
                self._set_heater_state(HEATER_OFF, now_time, force=True)
                self._log_state(
                    current_temp=current_temp,
                    rate=rate,
                    predicted_off_temp=predicted_off_temp,
                )
                return self.heater_state

            # OFF decision while heating. Early cut-off is used to compensate for
            # temperature overshoot after relay OFF.
            if self.heater_state == HEATER_ON:
                print(f"[heater_control_Algorithm] HEATER_ON: Checking OFF condition")
                # Maintenance-mode hard cut: once we've already gone through one full
                # cycle, the system's coast characteristic is known. Cut aggressively
                # to prevent multi-degree overshoot during maintenance.
                if self.predictive_off_fired:
                    # Adaptive ON-duration limit:
                    # - Near target (within 2°C): short maintenance pulse (1.5 sec)
                    # - Moderately below (2-5°C): medium recovery pulse (4 sec)
                    # - Far below (>5°C): long recovery pulse (8 sec)
                    # This prevents overshoot near target while allowing the heater to
                    # catch up quickly when temperature is well below target.
                    temp_diff = required_temp - current_temp
                    if temp_diff <= 2.0:
                        max_on_time = 1.5     # maintenance mode
                    elif temp_diff <= 5.0:
                        max_on_time = 4.0     # moderate recovery
                    else:
                        max_on_time = 8.0     # full recovery

                    time_on = now_time - self.last_state_change_time
                    if time_on >= max_on_time:
                        print(f"[heater_control_Algorithm] DECISION: Time-limit cut - time_on={time_on:.2f}s, max_on_time={max_on_time:.2f}, temp_diff={temp_diff:.2f}")
                        self._set_heater_state(HEATER_OFF, now_time, force=True)
                        self._log_state(current_temp=current_temp, rate=rate, predicted_off_temp=predicted_off_temp)
                        return self.heater_state

                # Force OFF at min_early_margin regardless of hold time for first cycle
                if current_temp >= (required_temp - self.min_early_margin):
                    print(f"[heater_control_Algorithm] DECISION: Turning OFF - current_temp({current_temp:.2f}) >= required_temp - min_early_margin({required_temp - self.min_early_margin:.2f})")
                    self._set_heater_state(HEATER_OFF, now_time, force=True)
                    self.predictive_off_fired = True
                elif current_temp >= predicted_off_temp:
                    print(f"[heater_control_Algorithm] DECISION: Turning OFF - current_temp({current_temp:.2f}) >= predicted_off_temp({predicted_off_temp:.2f})")
                    self._set_heater_state(HEATER_OFF, now_time, force=True)
                    self.predictive_off_fired = True
                else:
                    if current_temp >= predicted_off_temp:
                        print(f"[heater_control_Algorithm] DECISION: Cannot turn OFF - hold_time constraint")
                    else:
                        print(f"[heater_control_Algorithm] DECISION: Staying ON - current_temp({current_temp:.2f}) < predicted_off_temp({predicted_off_temp:.2f})")

                self._log_state(
                    current_temp=current_temp,
                    rate=rate,
                    predicted_off_temp=predicted_off_temp,
                )
                return self.heater_state

            # ON decision while cooling. Hysteresis prevents rapid relay toggling
            # close to the target.
            # Once predictive OFF has fired, use a tighter band to prevent re-engaging
            # the heater during coast.
            if self.predictive_off_fired:
                turn_on_temp = required_temp - 0.5
            else:
                turn_on_temp = required_temp - self.hysteresis

            print(f"[heater_control_Algorithm] HEATER_OFF: Checking ON condition - turn_on_temp={turn_on_temp:.2f}")
            print(f"[heater_control_Algorithm] COOLING_ON_CHECK: predictive_off_fired={self.predictive_off_fired}, turn_on_temp={turn_on_temp:.2f}, current_temp={current_temp:.2f}")

            if current_temp <= turn_on_temp and self._can_change_state(now_time):
                print(f"[heater_control_Algorithm] DECISION: Turning ON - current_temp({current_temp:.2f}) <= turn_on_temp({turn_on_temp:.2f})")
                self._set_heater_state(HEATER_ON, now_time)
            else:
                if current_temp <= turn_on_temp:
                    print(f"[heater_control_Algorithm] DECISION: Cannot turn ON - hold_time constraint")
                else:
                    print(f"[heater_control_Algorithm] DECISION: Staying OFF - current_temp({current_temp:.2f}) > turn_on_temp({turn_on_temp:.2f})")

            self._log_state(
                current_temp=current_temp,
                rate=rate,
                predicted_off_temp=predicted_off_temp,
            )
            return self.heater_state

        except Exception as exc:
            # Fail-safe behavior: any unexpected error must turn heater OFF.
            print(f"[heater_control_Algorithm] ERROR: Heater update failed: {exc}")
            try:
                self.heater_state = HEATER_OFF
                self.last_state_change_time = time.monotonic()
            except Exception:
                pass
            return HEATER_OFF

    def _startup_decision(self, current_temp: float, required_temp: float) -> bool:
        """
        Decide heater state before enough history is available.

        Args:
            current_temp:
                Current measured temperature.
            required_temp:
                Target temperature.

        Returns:
            True if heater should be ON, otherwise False.
        """
        try:
            margin = required_temp - self.startup_margin
            decision = current_temp < margin
            print(f"[heater_control_Algorithm] STARTUP_DECISION: current={current_temp:.2f}, required={required_temp:.2f}, "
                  f"margin={self.startup_margin:.2f}, turn_on_temp={margin:.2f}, decision={'ON' if decision else 'OFF'}")
            return decision

        except Exception as exc:
            print(f"[heater_control_Algorithm] ERROR: Startup heater decision failed: {exc}")
            return HEATER_OFF

    def _calculate_rising_rate(self) -> float:
        """
        Calculate filtered temperature rise rate.

        Returns:
            Filtered temperature rise rate in degree Celsius per update interval.
        """
        try:
            if len(self.temp_history) < 2:
                print(f"[heater_control_Algorithm] RATE_CALC: Insufficient samples for rate calculation")
                return 0.0

            old_temp = float(self.temp_history[0])
            new_temp = float(self.temp_history[-1])
            interval_count = len(self.temp_history) - 1

            if interval_count <= 0:
                return 0.0

            raw_rate = (new_temp - old_temp) / float(interval_count)
            print(f"[heater_control_Algorithm] RATE_CALC: old_temp={old_temp:.2f}, new_temp={new_temp:.2f}, "
                  f"interval_count={interval_count}, raw_rate={raw_rate:.4f}")

            # Clamp unrealistic spikes/noise bursts. This prevents one bad sensor
            # sample from causing an aggressive early cut-off.
            clamped_rate = max(-0.2, min(0.2, raw_rate))
            if clamped_rate != raw_rate:
                print(f"[heater_control_Algorithm] RATE_CALC: Clamped rate from {raw_rate:.4f} to {clamped_rate:.4f}")

            # Low-pass filter the rate to smooth sudden sample-to-sample changes.
            old_filtered = self.filtered_rate
            self.filtered_rate = (
                self.rate_alpha * clamped_rate
                + (1.0 - self.rate_alpha) * self.filtered_rate
            )
            print(f"[heater_control_Algorithm] RATE_CALC: Filtering - alpha={self.rate_alpha}, "
                  f"old_filtered={old_filtered:.4f}, new_filtered={self.filtered_rate:.4f}")

            # Deadband close to zero to avoid reacting to very small noise.
            if abs(self.filtered_rate) < self.rate_deadband:
                print(f"[heater_control_Algorithm] RATE_CALC: Rate {self.filtered_rate:.4f} below deadband {self.rate_deadband}, setting to 0")
                self.filtered_rate = 0.0

            return self.filtered_rate

        except Exception as exc:
            print(f"[heater_control_Algorithm] ERROR: Rising-rate calculation failed: {exc}")
            self.filtered_rate = 0.0
            return 0.0

    def _calculate_predicted_off_temp(self, required_temp: float, rate: float) -> float:
        """
        Calculate predicted heater OFF temperature.

        Args:
            required_temp:
                Target temperature.
            rate:
                Filtered temperature rise rate.

        Returns:
            Predicted OFF temperature in degree Celsius.
        """
        try:
            required_temp = float(required_temp)
            rate = float(rate)

            print(f"[heater_control_Algorithm] PREDICTION: required_temp={required_temp:.2f}, rate={rate:.4f}, "
                  f"k_predict_sec={self.k_predict_sec:.2f}")

            if rate <= 0.0:
                # If temperature is not rising, do not cut too early.
                predicted_rise = self.min_early_margin
                print(f"[heater_control_Algorithm] PREDICTION: rate<=0, using min_early_margin={predicted_rise:.2f}")
            else:
                predicted_rise = self.k_predict_sec * rate
                print(f"[heater_control_Algorithm] PREDICTION: raw_predicted_rise={predicted_rise:.4f}")
                predicted_rise = max(self.min_early_margin, predicted_rise)
                predicted_rise = min(self.max_early_cut, predicted_rise)
                print(f"[heater_control_Algorithm] PREDICTION: clamped_predicted_rise={predicted_rise:.4f} (bounds: min={self.min_early_margin}, max={self.max_early_cut})")

            predicted_off_temp = required_temp - predicted_rise
            print(f"[heater_control_Algorithm] PREDICTION: raw_predicted_off_temp={predicted_off_temp:.2f}")

            # Keep the prediction inside a safe and predictable band.
            min_off_temp = required_temp - self.max_early_cut
            max_off_temp = required_temp - self.min_early_margin
            predicted_off_temp = max(min_off_temp, min(max_off_temp, predicted_off_temp))
            
            print(f"[heater_control_Algorithm] PREDICTION: final_predicted_off_temp={predicted_off_temp:.2f} "
                  f"(allowed range: {min_off_temp:.2f} to {max_off_temp:.2f})")

            return predicted_off_temp

        except Exception as exc:
            print(f"[heater_control_Algorithm] ERROR: Predicted OFF temperature calculation failed: {exc}")
            return float(required_temp) if required_temp is not None else 0.0

    def _can_change_state(self, now_time: float) -> bool:
        """
        Check whether relay state is allowed to change.

        Args:
            now_time:
                Current monotonic time in seconds.

        Returns:
            True if minimum hold time has elapsed, otherwise False.
        """
        try:
            time_diff = float(now_time) - self.last_state_change_time
            can_change = time_diff >= self.min_hold_sec
            
            if not can_change:
                print(f"[heater_control_Algorithm] HOLD_TIME: Time since last change={time_diff:.2f}s < min_hold={self.min_hold_sec:.2f}s, state change blocked")
            else:
                print(f"[heater_control_Algorithm] HOLD_TIME: Time since last change={time_diff:.2f}s >= min_hold={self.min_hold_sec:.2f}s, state change allowed")
            
            return can_change

        except Exception as exc:
            print(f"[heater_control_Algorithm] ERROR: Hold-time check failed: {exc}")
            return False

    def _set_heater_state(self, new_state: bool, now_time: float, force: bool = False) -> None:
        """
        Update heater state and remember transition time.

        Args:
            new_state:
                Desired heater state.
            now_time:
                Current monotonic time in seconds.
            force:
                If True, update state immediately without hold-time logic.
                Used for safety OFF when target temperature is reached.
        """
        try:
            new_state = bool(new_state)
            old_state = self.heater_state

            if force or self.heater_state != new_state:
                self.heater_state = new_state
                self.last_state_change_time = float(now_time)
                print(f"[heater_control_Algorithm] STATE_CHANGE: {self.name} state changed from {'ON' if old_state else 'OFF'} "
                      f"to {'ON' if new_state else 'OFF'} (force={force})")
            else:
                print(f"[heater_control_Algorithm] STATE_CHANGE: {self.name} state unchanged ({'ON' if new_state else 'OFF'}), force={force}")

        except Exception as exc:
            print(f"[heater_control_Algorithm] ERROR: Failed to set heater state: {exc}")
            self.heater_state = HEATER_OFF
            self.last_state_change_time = time.monotonic()

    def _log_state(self, current_temp: float, rate: float, predicted_off_temp: float) -> None:
        """
        Print controller state for debugging and log analysis.

        Args:
            current_temp:
                Current measured temperature.
            rate:
                Filtered rise rate.
            predicted_off_temp:
                Predicted temperature where heater should turn OFF.
        """
        try:
            print(
                f"[heater_control_Algorithm] STATE: name={self.name}, "
                f"temp={float(current_temp):.2f}, "
                f"rate={float(rate):.4f}, "
                f"predicted_off={float(predicted_off_temp):.2f}, "
                f"heater={'ON' if self.heater_state else 'OFF'}"
            )

        except Exception as exc:
            # Logging failure must never affect heater control.
            print(f"[heater_control_Algorithm] ERROR: Heater log failed: {exc}")