import { useEffect } from "react";
import { CircleMarker, MapContainer, TileLayer, useMap, useMapEvents } from "react-leaflet";

type Coordinates = { latitude: number; longitude: number };
const BENGALURU_VIEW: [number, number] = [12.9716, 77.5946];

function MapClick({ onSelect }: { onSelect: (coordinates: Coordinates) => void }) {
  useMapEvents({
    click(event) {
      onSelect({ latitude: event.latlng.lat, longitude: event.latlng.lng });
    },
  });
  return null;
}

function MoveTo({ coordinates }: { coordinates?: Coordinates }) {
  const map = useMap();
  useEffect(() => {
    if (coordinates) map.setView([coordinates.latitude, coordinates.longitude], Math.max(map.getZoom(), 15));
  }, [coordinates, map]);
  return null;
}

export default function LocationPicker({
  coordinates,
  onSelect,
}: {
  coordinates?: Coordinates;
  onSelect: (coordinates: Coordinates) => void;
}) {
  const center: [number, number] = coordinates
    ? [coordinates.latitude, coordinates.longitude]
    : BENGALURU_VIEW;

  return (
    <div className="mt-4 h-64 overflow-hidden rounded-2xl border border-slate-200">
      <MapContainer center={center} zoom={coordinates ? 15 : 12} scrollWheelZoom className="h-full w-full">
        <TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        <MapClick onSelect={onSelect} />
        <MoveTo coordinates={coordinates} />
        {coordinates && <CircleMarker center={[coordinates.latitude, coordinates.longitude]} radius={9} pathOptions={{ color: "#15803d", fillColor: "#22c55e", fillOpacity: 0.9 }} />}
      </MapContainer>
    </div>
  );
}
