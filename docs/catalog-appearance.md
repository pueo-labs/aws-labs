# Catalog appearance and offline checks

Choose **System**, **Light** or **Dark** in the catalog, workbench or
either standalone preview. System follows the operating system immediately.
A manual choice survives changes to system appearance. Pages on one origin
share only the presentation value in `aws-labs-theme`. A valid `?theme=`
choice also sets it. Invalid URL values leave a valid stored choice alone.

When storage is unavailable, the current document keeps the choice in
memory. A new document may revert to System. Opening separate files directly
does not guarantee shared storage. To compare navigation locally, serve
just the catalog from the repository root.

~~~sh
python -m http.server 8000 --bind 127.0.0.1 --directory catalog
~~~

Open [the catalog](http://127.0.0.1:8000/). These captures use synthetic
fixtures. The simulated denied actions do not invoke a backend, and the
price cards remain unmeasured estimates. Appearance never enables a Studio
action or changes a policy result.

| Equipment checkout | Member operations |
| --- | --- |
| ![Restricted equipment denied with no backend invocation, light](assets/agentcore-light.png) | ![Loan policy denies disbursement, light](assets/agentcore-member-services-light.png) |
| ![Restricted equipment denied with no backend invocation, dark](assets/agentcore-dark.png) | ![Loan policy denies disbursement, dark](assets/agentcore-member-services-dark.png) |

## Recheck after a change

Run `node --test tests/catalog-theme.test.mjs` for the shared controller.
The following browser checks use the static server above.

1. Change system appearance while System is selected. Select the opposite
   palette and change the OS again. The selected button remains underlined
   and pressed. Follow Dedicated Preview, Catalog and Workbench links.
   Verify the choice across reloads, back navigation and other tabs.
2. Disable storage and repeat the live changes within each page. Select
   System again to rejoin the OS setting. Tab through controls and check
   the focus outline, including the registration switch. The static
   workbench's unavailable Studio actions stay disabled with dashed borders.
3. Request reduced motion. Check that drift, pulse and entrance movement
   stop. Reserve CAM-900 and check the DENY result and zero restricted
   writes. Open Loan Policy and attempt disbursement. Confirm DENY and
   zero ledger mutations. Open Cost and confirm the unmeasured label.
4. Check both previews at 375 and 1180 CSS pixels. With reduced motion,
   a local Edge run sampled foreground and nearest opaque background
   colors for 43 visible text elements in checkout and 27 in member
   operations per palette. Minimum ratios were 5.71 and 5.49 in light,
   8.19 and 8.08 in dark. This sample excludes composited gradients,
   transient frames and hidden panels. It is not a full accessibility audit.

The [WCAG minimum contrast guide](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)
sets a 4.5 to 1 threshold for normal text. The implementation uses
[media query changes](https://developer.mozilla.org/en-US/docs/Web/API/MediaQueryList/change_event)
and [reduced motion](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/@media/prefers-reduced-motion)
without a theme package.
