# Camera pixel sizes

These references give the native pitch in micrometers per pixel. Published values come from the camera manufacturer. Derived values estimate square-pixel pitch by dividing the published sensor width by the width of the full-sensor Large still image and converting millimeters to micrometers. The rounded sensor dimensions limit the accuracy of that estimate. Binning and resampling can change the effective pitch of an individual image.

The application bundles these model facts as an offline lookup. It keeps embedded pitch ahead of the catalog and recognizes verified model names and documented identifier variants. The ASI294MM Pro row documents a camera with multiple native readout modes. Its pitch comes from the image metadata or a panel override.

| Camera | Pitch (µm) | Evidence | Manufacturer source |
| --- | ---: | --- | --- |
| Canon EOS 6D | 6.55 | Published | [Canon specifications](https://www.cla.canon.com/en/p/eos-6d) |
| Canon EOS 6D Mark II | 5.67 | Published | [Canon specifications](https://www.cla.canon.com/en/p/eos-6d-mark-ii) |
| Canon EOS R5 | 4.40 | Published | [Canon specifications](https://www.usa.canon.com/support/p/eos-r5) |
| Canon EOS R6 | 6.56 | Published | [Canon specifications](https://www.usa.canon.com/support/p/eos-r6) |
| Canon EOS R6 Mark II | 6.00 | Published | [Canon specifications](https://www.usa.canon.com/support/p/eos-r6-mark-ii) |
| Canon EOS R7 | 3.20 | Published | [Canon specifications](https://www.usa.canon.com/support/p/eos-r7) |
| Canon EOS R8 | 6.00 | Published | [Canon specifications](https://www.usa.canon.com/support/p/eos-r8) |
| Fujifilm X-T3 | 3.77 | Derived from 23.5 mm and 6240 px | [Fujifilm specifications](https://fujifilm-dsc.com/en/manual/x-t3/technical_notes/spec/index.html) |
| Fujifilm X-T4 | 3.77 | Derived from 23.5 mm and 6240 px | [Fujifilm specifications](https://www.fujifilm-x.com/en-sg/products/cameras/x-t4/) |
| Fujifilm X-T5 | 3.04 | Derived from 23.5 mm and 7728 px | [Fujifilm specifications](https://www.fujifilm-x.com/en-sg/products/cameras/x-t5/specifications/) |
| Nikon D5300 | 3.92 | Derived from 23.5 mm and 6000 px | [Nikon specifications](https://nij.nikon.com/products/lineup/slr/d5300/spec.html) |
| Nikon D5600 | 3.92 | Derived from 23.5 mm and 6000 px | [Nikon specifications](https://nij.nikon.com/products/lineup/slr/d5600/spec.html) |
| Nikon D750 | 5.97 | Derived from 35.9 mm and 6016 px | [Nikon specifications](https://nij.nikon.com/products/lineup/slr/d750/spec.html) |
| Nikon D850 | 4.35 | Derived from 35.9 mm and 8256 px | [Nikon specifications](https://imaging.nikon.com/imaging/lineup/dslr/d850/) |
| Nikon Z 6 | 5.94 | Derived from 35.9 mm and 6048 px | [Nikon specifications](https://imaging.nikon.com/imaging/lineup/mirrorless/z_6/) |
| Nikon Z 6II | 5.94 | Derived from 35.9 mm and 6048 px | [Nikon reference manual](https://onlinemanual.nikonimglib.com/z7II_z6II/en/15_technical_notes_08.html) |
| Nikon Z 7 | 4.35 | Derived from 35.9 mm and 8256 px | [Nikon specifications](https://imaging.nikon.com/imaging/lineup/mirrorless/z_7/) |
| Nikon Z 7II | 4.35 | Derived from 35.9 mm and 8256 px | [Nikon reference manual](https://onlinemanual.nikonimglib.com/z7II_z6II/en/15_technical_notes_08.html) |
| Nikon Z 8 | 4.35 | Derived from 35.9 mm and 8256 px | [Nikon specifications](https://imaging.nikon.com/imaging/lineup/mirrorless/z_8/) |
| Sony α7R (ILCE-7R) | 4.88 | Derived from 35.9 mm and 7360 px | [Sony specifications](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7r/specifications) |
| Sony α7 III (ILCE-7M3) | 5.93 | Derived from 35.6 mm and 6000 px | [Sony specifications](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7m3/specifications) |
| Sony α7 IV (ILCE-7M4) | 5.12 | Derived from 35.9 mm and 7008 px | [Sony specifications](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7m4/specifications), [Sony product page](https://electronics.sony.com/imaging/interchangeable-lens-cameras/all-interchangeable-lens-cameras/p/ilce7m4-b) |
| Sony α7R IV (ILCE-7RM4) | 3.76 | Derived from 35.7 mm and 9504 px | [Sony specifications](https://www.sony.com/lr/electronics/interchangeable-lens-cameras/ilce-7rm4/specifications) |
| Sony α7R IV (ILCE-7RM4A) | 3.76 | Derived from 35.7 mm and 9504 px | [Sony sensor specifications](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7rm4a/specifications), [Sony still image specifications](https://www.sony.com/en-qa/electronics/interchangeable-lens-cameras/ilce-7rm4a/specifications) |
| Sony α7R V (ILCE-7RM5) | 3.76 | Derived from 35.7 mm and 9504 px | [Sony specifications](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7rm5/specifications) |
| ZWO ASI1600MM Pro | 3.8 | Published | [ZWO camera manual](https://i.zwoastro.com/zwo-website/manuals/ASI1600_Manual_EN_V1.5.pdf) |
| ZWO ASI183MC Pro, ASI183MM Pro | 2.4 | Published | [ZWO specifications](https://us.zwoastro.com/products/asi183) |
| ZWO ASI2600MC Pro, ASI2600MM Pro | 3.76 | Published | [ZWO specifications](https://www.zwoastro.com/product/new-asi2600mm-mc-pro/) |
| ZWO ASI294MC Pro | 4.63 | Published | [ZWO specifications](https://us.zwoastro.com/products/asi294) |
| ZWO ASI294MM Pro | 2.3 (Bin 1) | Published. ZWO also documents a 4.6 µm standard Bin 2 readout mode for this model. | [ZWO specifications](https://us.zwoastro.com/products/asi294) |
| ZWO ASI533MC Pro, ASI533MM Pro | 3.76 | Published | [ZWO camera manual](https://i.zwoastro.com/wp-content/uploads/2024/07/9f26af0bec5c60ea84107dfec8314859.pdf) |
| ZWO ASI585MC Pro | 2.90 | Published | [ZWO comparison](https://www.zwoastro.com/compare/) |
