document.addEventListener("DOMContentLoaded", () => {
  const engineType = document.getElementById("id_engine_type");
  const engineVolume = document.getElementById("id_engine_volume_cc");
  if (!engineType || !engineVolume) return;

  const volumeField = engineVolume.closest("p");
  const updateVolumeField = () => {
    const electric = engineType.value === "electric";
    if (volumeField) volumeField.hidden = electric;
    engineVolume.required = !electric;
    if (electric) engineVolume.value = "";
  };

  engineType.addEventListener("change", updateVolumeField);
  updateVolumeField();
});
