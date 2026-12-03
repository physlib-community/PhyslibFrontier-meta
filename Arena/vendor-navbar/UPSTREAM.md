# Physlib website navigation and theme

Arena adapts the published Physlib navbar and footer from the Physlib website repository. The source links below use the same revision as the vendored Globe. [Physlib website license](LICENSE-physlib.txt)

- The Arena header links to its own views. The [theme script](../public/physlib-navbar.js) and header toggle adapt the upstream theme controls. Theme toggle
- The [page](../public/index.html) also adapts the rendered footer and retains the Physlib maintenance credit. Footer · [Physlib team](https://physlib.io/team)
- [Theme styles](../public/physlib-theme.css) extract Physlib colors and shared styles. [Navigation styles](../public/physlib-navbar.css) select compiled rules for the standalone navigation and adjusts them for its shadow root. Blue palette · Global styles · [Tailwind CSS license](LICENSE-tailwind.txt)

The Physlib build uses HeroUI React and Styles 3.0.3. The release source and package archives provide Apache 2.0 text. The package manifests identify MIT, so the HeroUI repository’s MIT notice is also included. [Apache 2.0 text](LICENSE-heroui.txt) · [MIT notice](LICENSE-heroui-mit.txt) · [HeroUI v3.0.3 source license](https://github.com/heroui-inc/heroui/blob/6ba22c64202feea04f46c83f091738f5c05c49d6/LICENSE)

Arena serves Geist and Geist Mono locally under the SIL Open Font License. [Geist license](../public/fonts/OFL.txt)

Arena About uses the shared editorial frame, typography, section navigation, and Markdown table rules from Physlib Project Priorities. The [shared stylesheet](../public/physlib-theme.css) expands the upstream Tailwind utilities into plain CSS for the static frontend. Editorial layout · Project Priorities · Shared prose and navigation rules
