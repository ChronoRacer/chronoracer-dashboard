"""
GPS samples as everything downstream sees them: GpsSample (one position, its
time and fix) and GpsFeed (samples from the RaceBox's per-frame event, fanned
out to listeners — the lap timer, the track recorder). Its own package
because both tracks and timing use it; neither depends on the other for it.
"""
