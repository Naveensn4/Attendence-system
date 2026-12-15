from pathlib import Path
from urllib.request import urlretrieve
p=Path(__file__).parent/'models'; p.mkdir(exist_ok=True)
for name,folder,file in [('yunet','face_detection_yunet','face_detection_yunet_2023mar.onnx'),('sface','face_recognition_sface','face_recognition_sface_2021dec.onnx')]:
 urlretrieve(f'https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/{folder}/{file}',p/(name+'.onnx'))
