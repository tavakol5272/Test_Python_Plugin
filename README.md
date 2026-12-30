# Tracking Data Quality Score

MoveApps

Github repository: https://github.com/tavakol5272/Test_Python_Plugin

## Description
This App rates the quality of tracking data. For each track it checks how complete and regular the locations are and whether the movement speeds are realistic, and combines this into one quality score and class.

## Documentation
Tracking data often have gaps, irregular location times or locations that are clearly wrong. This App helps to find out quickly which tracks are reliable and which need a closer look before they are analysed.

For each track, the App answers three questions:

1. **Is the track complete?** The number of recorded locations is compared with the number that should have been recorded between the first and the last location.
2. **Is the track regular?** The times between consecutive locations are compared with the time that is expected.
3. **Are the movements realistic?** The App checks how many movements between consecutive locations are slower than the highest speed that is realistic for the animal.

Each answer is given as a score from 0 (bad) to 100 (perfect). Together they give the overall quality score, in which completeness counts most, followed by speed and then regularity. The score is translated into a class: Excellent (90 or more), Good (75 to below 90), Moderate (60 to below 75) or Poor (below 60).

The result is a table with one row per track. If an animal was tagged several times, it can have several tracks and therefore several rows.

### Application scope
#### Generality of App usability
This App was developed for any taxonomic group.

#### Required data properties
The App should work for any kind of (location) data. It is most informative for tags with one fixed sampling interval. The scores are less meaningful for tags that change their interval (e.g. between day and night) or record in bursts.

### Input type
`movingpandas.TrajectoryCollection`

### Output type
`movingpandas.TrajectoryCollection`

### Artefacts
`tracking_quality_report.csv`: table with one row per track and these columns:

- `track_id`: name of the track
- `total_observations`: number of locations received by the App
- `valid_observations`: number of locations with possible coordinates; only these are used for the scores
- `completeness_score`: recorded locations as a percentage of the expected locations, at most 100
- `regularity_score`: agreement of the time intervals with the expected interval, from 0 to 100
- `speed_score`: percentage of movements that are not faster than the maximum plausible speed
- `maximum_gap_minutes`: longest time between two consecutive locations, in minutes
- `maximum_speed_kmh`: highest speed between two consecutive locations, in km/h
- `quality_score`: overall score, from 0 to 100
- `quality_class`: Excellent, Good, Moderate, Poor or Insufficient data

### Settings
**Expected sampling interval** (`expected_interval_minutes`): time that should lie between two consecutive locations, as programmed on the tag. Unit: `minutes`. Default: `60`.

**Maximum plausible speed** (`max_speed_kmh`): highest speed that is realistic for the tracked species. Unit: `km/h`. Default: `100`.

### Changes in output data
The input data remains unchanged.

### Errors and null handling
**Settings:** If a setting is empty, not a number, or not greater than 0, the App stops with an error message that names the setting.

**Input data without tracks:** The App logs a warning, creates no table and returns no data. A following App may then stop with an error.

**Tracks with fewer than two valid locations:** The track is listed with the class `Insufficient data` and without scores.

**Tracks with only one location:** MoveApps removes these before the data reach the App, so they are missing from the table.

**Common problem, unexpectedly low scores:** The expected sampling interval probably does not match the tag. A tag that records every 4 hours gets low scores with an expected interval of 60 minutes.

**Common problem, good score despite the wrong interval:** If a tag records much more often than expected, completeness is still 100 and only the regularity score is low. Always check the regularity score as well.

### Technical details
- The scores are calculated per track with `pandas` and `numpy`.
- `quality_score` = (0.25 × completeness + 0.15 × regularity + 0.20 × speed) / 0.60.
- Expected number of locations = rounded (track duration / expected interval) + 1.
- Regularity is the mean of 1 − |interval − expected interval| / expected interval, limited to 0–1. Intervals of twice the expected length or more count as 0.
- Speeds are straight-line speeds between consecutive locations, based on haversine distances (Earth radius 6371 km). They underestimate the real speed when intervals are long.
- Projected data are converted to longitude/latitude on a copy for the calculation.
- Duplicate timestamps within a track are already removed by `movingpandas` and are therefore not reported.