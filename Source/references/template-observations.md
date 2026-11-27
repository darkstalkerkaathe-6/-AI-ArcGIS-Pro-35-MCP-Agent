# Source image review

Inspected original image contact sheet alongside extracted CIM frames. These are source-specific patterns, not universal settings.

- Coastal sampling: large national panel plus South China Sea inset; gray selected coastal provinces, categorical colored sample points and blue rivers; compact lower-left legend. Requires actual sample coordinates and class meanings.
- Guizhou: dominant regional terrain map with national locator inset in the upper left, city names inside study area, nearby province labels outside. Inset is overlaid, not equal-sized side-by-side panels. Source terrain uses a purple/green ramp; do not impose Shaanxi elevation breaks.
- Shaanxi: left national locator above a shared legend area; middle elevation and right land cover at the same regional extent. The accepted later recording uses larger fonts and arrows than the original image.
- Yunnan: two main panels side by side with a separate small maritime inset. Source has a terrain gradient, boundary shading and sparse geography outside the province. Keep source elevation limits tied to the actual new DEM.
- Pearl River: globe/continental locator plus national locator above a wide basin terrain panel; small maritime inset. Preserve the globe panel's projection choice and central longitude/latitude intentionally rather than reusing a planar map camera.
- Jiangning: source CIM contains five frames, including small inset and multi-level administrative context. No standalone reference JPEG was indexed; visual validation still requires opening/rendering the extracted project layout.
- Shanxi: data and palette are indexed, but no original project package/reference JPEG was found in that tutorial folder. Use the verified triple-panel recipe as a starting candidate, not a falsely certified source layout.

When adapting, keep all source frame roles explicit, recalculate spatial extents in the target map CRS, rebuild names/legends/grids and apply the current large-type profile. Never copy the source region's city text or numeric terrain breaks to a different region without data verification.
