# Design

**Equality, not coverage.** A set contained in another (`[beh]` in `[dicoms, physio, beh]`) would let a session whose physio was forgotten pass as the smaller set. Streams must equal a set. A reviewer's `faire mark` is the way to leave a stream out of a session that has one of the larger sets.

**Streams of a session** are the streams of the set equal to the streams indexed for the sample plus those marked `partial` or `missing`, else of the only set containing them, so a stream not yet indexed shows as pending as today. While several sets contain them, the status holds those streams only. A column that is absent means the stream is not part of the session. The plan's ma-DMP copy in the dataset (`.faire/dmp.json`) is the source of the sets.

**No match** (several sets, or none) reports the sets that contain every stream of the session and what each lacks, or states that no set contains them (a stray stream).

**Default.** Without `session_sets`, the plan has one set holding every stream, which is today's behavior.

**Out of scope.** Session opening (primary sources) and rule ordering are unchanged.
