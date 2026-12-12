import sampleComic from "../media/sample-comic.webp";
import { Button, Modal } from "./ui";

export { sampleComic };
export const sampleComicDescription = "四格漫画成品示例，含单独排版的中文对白";

export function SampleComicDialog({
  onClose,
  onCreate,
}: {
  onClose: () => void;
  onCreate?: () => void;
}) {
  return (
    <Modal title="漫画成品示例" onClose={onClose}>
      <figure>
        <img
          className="studio-sample-image"
          src={sampleComic}
          width={1100}
          height={825}
          alt={sampleComicDescription}
        />
        <figcaption className="field-note mt-3">
          这是项目已有的成品样张。底图和对白分别处理，改字不用重新画图。
        </figcaption>
      </figure>
      {onCreate && (
        <Button className="mt-4" onClick={onCreate}>
          做一篇自己的漫画
        </Button>
      )}
    </Modal>
  );
}
