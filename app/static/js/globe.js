/*
 * 3D globe (CesiumJS). Satellite imagery + world terrain come from Cesium ion, which needs a token
 * (CESIUM_ION_TOKEN in .env, served by /api/config). Without a token we fall back to OpenStreetMap.
 * Cesium itself is loaded from cesium.com in index.html; if that fails, `window.Cesium` is undefined
 * and the 3D button reports it instead of breaking the page.
 */
const Globe = (() => {
  const COLOR = { normal: "#ffc107", selected: "#ffffff", alert: "#ff5a4f" };
  const MODEL_URI = "/static/models/cesium-air.glb";
  // The glTF nose points along +X (east at heading 0); OpenSky headings are compass bearings (0 = north),
  // so rotate the model by -90° to make them agree.
  const MODEL_HEADING_OFFSET = -Math.PI / 2;

  const ICON = "data:image/svg+xml;utf8," + encodeURIComponent(
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='32' height='32'>" +
    "<path fill='white' stroke='#0e1116' stroke-width='1.2' d='M12 1.5c.9 0 1.5.8 1.5 1.8V9l8 5v2l-8-2.3V19l2 1.5V22L12 21l-3.5 1v-1.5l2-1.5v-5.3l-8 2.3v-2l8-5V3.3c0-1 .6-1.8 1.5-1.8z'/></svg>");
  const MODEL_RANGE_M = 450_000; // below this camera height, every aircraft is drawn as a 3D model

  // Flightradar-style altitude ramp (metres -> colour): low = yellow, then green, cyan, blue, violet.
  const ALT_STOPS = [[0, "#ffd400"], [1500, "#9be000"], [3500, "#1fd16b"], [6000, "#14c8c8"], [9000, "#2f7bff"], [12000, "#8a4dff"]];
  function altitudeColor(m) {
    const v = Math.max(0, m || 0);
    for (let i = 1; i < ALT_STOPS.length; i++) {
      if (v <= ALT_STOPS[i][0]) {
        const [a, ca] = ALT_STOPS[i - 1], [b, cb] = ALT_STOPS[i];
        return Cesium.Color.lerp(Cesium.Color.fromCssColorString(ca), Cesium.Color.fromCssColorString(cb), (v - a) / (b - a), new Cesium.Color());
      }
    }
    return Cesium.Color.fromCssColorString(ALT_STOPS[ALT_STOPS.length - 1][1]);
  }

  let near = false;
  let viewer = null;
  let onPick = () => {};
  let selected = null;
  let trackEntities = [];
  const planes = new Map(); // icao24 -> { entity, alerts }

  async function ensure(pickHandler) {
    onPick = pickHandler || onPick;
    if (viewer) return viewer;
    if (!window.Cesium) throw new Error("Cesium n'a pas pu être chargé (connexion internet requise pour le globe 3D).");

    let token = null;
    try { token = (await (await fetch("/api/config")).json()).cesium_ion_token; } catch { /* no token */ }

    const options = {
      timeline: false, animation: false, geocoder: false, homeButton: false, navigationHelpButton: false,
      sceneModePicker: false, baseLayerPicker: false, fullscreenButton: false, infoBox: false,
      selectionIndicator: false, requestRenderMode: false,
    };
    if (token) {
      Cesium.Ion.defaultAccessToken = token;            // default base layer = Bing satellite imagery
      options.terrain = Cesium.Terrain.fromWorldTerrain();
    } else {
      options.baseLayer = new Cesium.ImageryLayer(new Cesium.OpenStreetMapImageryProvider({ url: "https://tile.openstreetmap.org/" }));
    }
    viewer = new Cesium.Viewer("globe", options);
    viewer.scene.globe.enableLighting = false;
    viewer.camera.setView({
      destination: Cesium.Cartesian3.fromDegrees(3, 36, 2_400_000),
      orientation: { heading: 0, pitch: Cesium.Math.toRadians(-60), roll: 0 },
    });

    viewer.camera.changed.addEventListener(updateLod);
    viewer.camera.percentageChanged = 0.1;

    // Map-like navigation: left-drag pans, right-drag/wheel zooms, ctrl/middle-drag tilts and rotates.
    const ctl = viewer.scene.screenSpaceCameraController;
    ctl.enableRotate = true; ctl.enableTranslate = true; ctl.enableZoom = true; ctl.enableTilt = true; ctl.enableLook = true;
    ctl.rotateEventTypes = Cesium.CameraEventType.LEFT_DRAG;
    ctl.tiltEventTypes = [Cesium.CameraEventType.MIDDLE_DRAG, Cesium.CameraEventType.PINCH,
      { eventType: Cesium.CameraEventType.LEFT_DRAG, modifier: Cesium.KeyboardEventModifier.CTRL }];
    ctl.zoomEventTypes = [Cesium.CameraEventType.RIGHT_DRAG, Cesium.CameraEventType.WHEEL, Cesium.CameraEventType.PINCH];
    ctl.minimumZoomDistance = 50;

    viewer.screenSpaceEventHandler.setInputAction((click) => {
      const picked = viewer.scene.pick(click.position);
      if (Cesium.defined(picked) && picked.id && planes.has(picked.id.id)) onPick(picked.id.id);
    }, Cesium.ScreenSpaceEventType.LEFT_CLICK);

    if (!token) return viewer;
    return viewer;
  }

  function orientation(position, headingDeg) {
    const hpr = new Cesium.HeadingPitchRoll(Cesium.Math.toRadians(headingDeg || 0) + MODEL_HEADING_OFFSET, 0, 0);
    return Cesium.Transforms.headingPitchRollQuaternion(position, hpr);
  }

  function style(icao) {
    const p = planes.get(icao);
    if (!p) return;
    const isSel = icao === selected;
    const base = p.alerts > 0 ? Cesium.Color.fromCssColorString(COLOR.alert) : altitudeColor(p.alt);
    p.entity.billboard.color = isSel ? Cesium.Color.WHITE : base;
    p.entity.billboard.scale = isSel ? 1.2 : 0.75;
    const model = p.entity.model;
    model.show = isSel || near;
    model.silhouetteColor = isSel ? Cesium.Color.WHITE : base;
    model.silhouetteSize = isSel || p.alerts > 0 ? 2 : 0;
  }

  function updateLod() {
    const height = viewer.camera.positionCartographic.height;
    const now = height < MODEL_RANGE_M;
    if (now === near) return;
    near = now;
    for (const icao of planes.keys()) style(icao);
  }

  function setAircraft(list, selectedIcao) {
    if (!viewer) return;
    selected = selectedIcao;
    const seen = new Set();
    for (const a of list) {
      const o = a.last_observation;
      if (!o || o.latitude == null || o.longitude == null) continue;
      seen.add(a.icao24);
      const position = Cesium.Cartesian3.fromDegrees(o.longitude, o.latitude, Math.max(o.baro_altitude || 0, 0));
      let p = planes.get(a.icao24);
      if (!p) {
        const entity = viewer.entities.add({
          id: a.icao24,
          position,
          orientation: orientation(position, o.heading),
          billboard: {
            image: ICON, rotation: -Cesium.Math.toRadians(o.heading || 0), alignedAxis: Cesium.Cartesian3.UNIT_Z,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
          model: {
            uri: MODEL_URI,
            show: false,
            minimumPixelSize: 40,
            maximumScale: 30_000,
            runAnimations: false,
          },
          label: {
            text: a.callsign || a.icao24, font: "11px Inter, sans-serif",
            fillColor: Cesium.Color.WHITE, outlineColor: Cesium.Color.fromCssColorString("#0e1116"), outlineWidth: 3,
            style: Cesium.LabelStyle.FILL_AND_OUTLINE, pixelOffset: new Cesium.Cartesian2(0, 24),
            distanceDisplayCondition: new Cesium.DistanceDisplayCondition(0, 900_000),
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
        });
        p = { entity, alerts: 0 };
        planes.set(a.icao24, p);
      } else {
        p.entity.position = position;
        p.entity.orientation = orientation(position, o.heading);
        p.entity.billboard.rotation = -Cesium.Math.toRadians(o.heading || 0);
      }
      p.alt = o.baro_altitude;
      p.alerts = a.alert_count || 0;
      style(a.icao24);
    }
    for (const [icao, p] of [...planes]) {
      if (!seen.has(icao)) { viewer.entities.remove(p.entity); planes.delete(icao); }
    }
  }

  function select(icao24, { fly = true } = {}) {
    const prev = selected;
    selected = icao24;
    style(prev); style(icao24);
    const p = planes.get(icao24);
    if (fly && viewer && p) {
      const pos = p.entity.position.getValue(viewer.clock.currentTime);
      viewer.camera.flyToBoundingSphere(new Cesium.BoundingSphere(pos, 1), {
        duration: 1.2, offset: new Cesium.HeadingPitchRange(0, Cesium.Math.toRadians(-45), 250_000),
      });
    }
  }

  function clearTrack() {
    if (!viewer) return;
    trackEntities.forEach((e) => viewer.entities.remove(e));
    trackEntities = [];
  }

  /** points: [{lat, lon, altitude, alert}] */
  function drawTrack(points, { fit = true } = {}) {
    if (!viewer) return;
    clearTrack();
    const pts = points.filter((p) => p.lat != null && p.lon != null);
    if (pts.length < 2) return;
    const positions = pts.map((p) => Cesium.Cartesian3.fromDegrees(p.lon, p.lat, Math.max(p.altitude || 0, 0)));
    trackEntities.push(viewer.entities.add({
      polyline: { positions, width: 3, material: Cesium.Color.fromCssColorString(COLOR.normal) },
    }));
    pts.forEach((p, i) => {
      if (!p.alert) return;
      trackEntities.push(viewer.entities.add({
        position: positions[i],
        point: { pixelSize: 9, color: Cesium.Color.fromCssColorString(COLOR.alert), outlineColor: Cesium.Color.WHITE, outlineWidth: 1, disableDepthTestDistance: Number.POSITIVE_INFINITY },
      }));
    });
    if (fit) {
      viewer.camera.flyToBoundingSphere(Cesium.BoundingSphere.fromPoints(positions), {
        duration: 1.2, offset: new Cesium.HeadingPitchRange(0, Cesium.Math.toRadians(-60), 0),
      });
    }
  }

  function setActive(active) {
    if (!viewer) return;
    viewer.useDefaultRenderLoop = active; // no rendering while the 2D map is shown
    if (active) viewer.resize();
  }

  return { altitudeColorCss: (m) => altitudeColor(m).toCssColorString(), ensure, setAircraft, select, drawTrack, clearTrack, setActive, get ready() { return !!viewer; }, get viewer() { return viewer; } };
})();
