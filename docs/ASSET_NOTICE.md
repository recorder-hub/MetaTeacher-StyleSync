# Asset Notice

This package is prepared for source-code release only.

The following categories are intentionally excluded:

- MetaHuman character assets.
- Custom teacher character meshes, textures, materials, clothing, and grooms.
- Generated facial-motion JSON files and generated audio files.
- Local MEDTalk/CosyVoice weights and generated datasets.
- Unreal binary build products and cache folders.

The runtime code expects the user to provide a local MetaHuman-compatible character under:

```text
/Game/MetaHumans/NewMetaHumanCharacter
```

The setup script can then duplicate the local character blueprint to:

```text
/Game/MetaHumans/teacher/BP_teacher_1
```

Do not commit private character assets or third-party assets unless their license explicitly allows public redistribution.

