import { Composition } from "remotion";
import { Andal, FPS, totalFrames } from "./Video";

export const Root = () => (
  <Composition id="Andal" component={Andal} durationInFrames={totalFrames} fps={FPS} width={1920} height={1080} />
);
